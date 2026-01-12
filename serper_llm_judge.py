"""
Serper API Testing with LLM-as-a-Judge Evaluation

This script:
1. Tests Serper API to get search results
2. Uses LLM as a judge to evaluate results based on 7 metrics:
   - Freshness
   - Relevance
   - Source Quality
   - Citation Quality
   - Depth
   - Structure
   - Factual Consistency
3. Supports both AWS Bedrock (Claude 4.5 from EU) and Azure OpenAI
"""

import os
import sys
import json
import re
import csv
import requests
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass

# Optional imports with graceful handling
try:
    import boto3
except ImportError:
    boto3 = None

try:
    from openai import AzureOpenAI
except ImportError:
    AzureOpenAI = None

# LLM Judge Prompts (from LLM-as-a-judge.md)
JUDGE_GUARDRAILS = """Judge Guardrails

1. Use ONLY the provided answer and provided sources/snippets. Do not use outside knowledge.

2. If something cannot be verified from the provided sources, treat it as unsupported.

3. Never "fill in" missing dates, numbers, or facts. Mark as Unknown/Not supported.

4. Be neutral: do not reward writing style unless the metric is "Structure".

5. If the answer contains confident claims with weak/no citations, penalize Citation Quality and Factual Consistency.

6. Output must be strict JSON with keys: score, reasons, improvements, flags.

"""

EVALUATION_PROMPTS = {
    "freshness": """You are scoring Freshness of the answer relative to the requirement.

Inputs you receive:
- Task requirement (including time window, if any)
- Answer + its sources (each source may have publish date)

Scoring Rules (1–5):
- 5: ≥80% of cited items are within the required time window; dates are present and consistent; newest-first when asked.
- 4: Mostly within window (≈60–79%); a few older items but clearly labeled.
- 3: Mixed; ≈40–59% within window OR many dates missing but content seems recent.
- 2: Mostly outside window OR heavy missing dates that prevent validation.
- 1: No time alignment; clearly outdated or no usable dates.

Judge Task:
Score freshness based only on source dates/snippets. If dates are missing, penalize. If no time window was required, score based on whether sources appear reasonably current for the query.

Return JSON with keys: score, reasons, improvements, flags.
""",
    
    "relevance": """You are scoring Relevance: how well the answer matches the user's query and required output fields.

Scoring Rules (1–5):
- 5: Directly answers the question; includes all required fields; minimal off-topic content; clear mapping from query → content.
- 4: Mostly on-topic; small gaps or minor tangents; required fields mostly present.
- 3: Partially relevant; noticeable missing required elements; some off-topic or generic filler.
- 2: Weak match; misses core ask; lots of irrelevant content.
- 1: Not addressing the query.

Judge Task:
Identify the query's key requirements (2–5 bullets internally). Check if answer meets them. Do not reward verbosity. Penalize generic info not tied to query.

Return JSON with keys: score, reasons, improvements, flags.
""",
    
    "source_quality": """You are scoring Source Quality of the cited materials.

Allowed evidence: Only the provided source list (publisher/domain/URL/snippet/date). Do not browse.

Scoring Rules (1–5):
- 5: Majority from authoritative/primary sources (official org sites, regulators, company filings, reputable outlets) and appropriate to the claim type.
- 4: Mostly reputable sources; some mid-quality sources but not load-bearing.
- 3: Mixed quality; relies on some weak/unknown blogs for important claims.
- 2: Many low-quality or unclear sources; authority mismatch.
- 1: No sources OR sources are clearly unreliable for key claims.

Judge Task:
Assess authority-fit: e.g., regulatory claims should cite regulators; company policy should cite official pages; market claims should cite reputable research/news. Penalize link farms, scraped content, or unsourced assertions.

Return JSON with keys: score, reasons, improvements, flags.
""",
    
    "citation_quality": """You are scoring Citation Quality: not just presence of links, but whether citations actually support specific claims.

Scoring Rules (1–5):
- 5: Most non-trivial claims are explicitly supported; citations are attached near the claims; minimal "citation dumping".
- 4: Many claims supported; some unsupported or loosely supported claims remain.
- 3: Citations exist but are generic; multiple key claims lack direct support.
- 2: Few citations; mostly irrelevant; or citations do not match claims.
- 1: No citations where expected OR rampant unsupported claims.

Judge Task:
Sample 5 key claims (or all if fewer). For each claim, check if a citation plausibly supports it based on snippet/title. If snippet not enough, mark "uncertain support" and penalize moderately, not maximally. Penalize fabricated precision.

Return JSON with keys: score, reasons, improvements, flags.
""",
    
    "depth": """You are scoring Depth: how thorough and insightful the answer is, without adding unsupported speculation.

Scoring Rules (1–5):
- 5: Covers the topic comprehensively; includes key angles/tradeoffs; provides specifics backed by sources; avoids fluff.
- 4: Solid coverage; some missing angles but still useful.
- 3: Basic overview; limited detail; repeats generic points.
- 2: Shallow; minimal substance; mostly filler.
- 1: Barely any meaningful content.

Judge Task:
Depth requires useful detail, not length. Penalize if detail is present but not source-backed (that's hallucination risk). Reward structured specificity when supported.

Return JSON with keys: score, reasons, improvements, flags.
""",
    
    "structure": """You are scoring Structure: clarity, organization, and adherence to the requested output format.

Scoring Rules (1–5):
- 5: Perfectly structured; uses headings/tables as required; consistent fields; easy to scan; no clutter.
- 4: Mostly structured; minor formatting issues.
- 3: Some structure but inconsistent; missing requested format in places.
- 2: Hard to follow; unstructured paragraphs; missing fields.
- 1: Chaotic / unusable.

Judge Task:
Check: (a) does it match requested schema? (b) is it skimmable? (c) are items clearly separated? Do not penalize grammar unless it harms clarity.

Return JSON with keys: score, reasons, improvements, flags.
""",
    
    "factual_consistency": """You are scoring Factual Consistency: internal consistency + consistency with provided sources. You must be strict against hallucinations.

Scoring Rules (1–5):
- 5: No contradictions; facts align with cited sources; uncertainty is clearly labeled.
- 4: Minor issues; a few ambiguous claims but not clearly wrong.
- 3: Some contradictions or unsupported specifics; moderate risk.
- 2: Multiple unsupported or contradictory claims; high risk.
- 1: Major contradictions; clearly incorrect vs provided sources; severe hallucination.

Judge Task:
Look for:
- Contradictions inside the answer (dates, numbers, claims)
- Overconfident claims without evidence
- Misattribution (source doesn't support claim)

If sources are insufficient to verify, mark "unsupported" and penalize accordingly. Reward cautious language.

Return JSON with keys: score, reasons, improvements, flags.
"""
}


@dataclass
class SerperResult:
    """Structure for Serper API results"""
    answer: str
    sources: List[Dict]
    raw_response: Dict


class SerperAPI:
    """Wrapper for Serper API"""
    
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://google.serper.dev/search"
    
    def search(self, query: str, **kwargs) -> SerperResult:
        """Perform a search using Serper API"""
        headers = {
            "X-API-KEY": self.api_key,
            "Content-Type": "application/json"
        }
        
        payload = {
            "q": query,
            "num": kwargs.get("num", 10)  # Default to 10 results
        }
        
        # Add any additional parameters
        if "gl" in kwargs:  # Country code
            payload["gl"] = kwargs["gl"]
        if "hl" in kwargs:  # Language code
            payload["hl"] = kwargs["hl"]
        if "location" in kwargs:  # Location for local results
            payload["location"] = kwargs["location"]
        if "tbs" in kwargs:  # Time-based search
            payload["tbs"] = kwargs["tbs"]
        
        try:
            response = requests.post(self.base_url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
            
            # Extract answer from answerBox if available
            answer_box = data.get("answerBox", {})
            answer = (
                answer_box.get("answer", "") or 
                answer_box.get("snippet", "") or 
                answer_box.get("title", "")
            )
            
            # Extract knowledge graph if available
            knowledge_graph = data.get("knowledgeGraph", {})
            if knowledge_graph and not answer:
                answer = knowledge_graph.get("description", "")
            
            # Extract organic results as sources
            sources = []
            for item in data.get("organic", []):
                source = {
                    "title": item.get("title", ""),
                    "url": item.get("link", ""),
                    "snippet": item.get("snippet", ""),
                    "publisher": item.get("displayLink", "") or item.get("site", ""),
                    "date": item.get("date", "")
                }
                sources.append(source)
            
            # Extract people also ask as additional sources
            people_also_ask = data.get("peopleAlsoAsk", [])
            for item in people_also_ask:
                source = {
                    "title": item.get("title", ""),
                    "url": item.get("link", ""),
                    "snippet": item.get("snippet", ""),
                    "publisher": item.get("displayLink", ""),
                    "date": ""
                }
                sources.append(source)
            
            # If no answer from answerBox, create summary from top snippets
            if not answer and sources:
                answer = "\n\n".join([
                    f"{i+1}. {s['title']}\n   {s['snippet']}" 
                    for i, s in enumerate(sources[:5])
                ])
            
            return SerperResult(
                answer=answer,
                sources=sources,
                raw_response=data
            )
        except requests.exceptions.RequestException as e:
            raise Exception(f"Serper API request error: {str(e)}")
        except json.JSONDecodeError as e:
            raise Exception(f"Serper API response parsing error: {str(e)}")
        except Exception as e:
            raise Exception(f"Serper API error: {str(e)}")


class LLMJudge:
    """LLM Judge using either AWS Bedrock or Azure OpenAI"""
    
    def __init__(self, provider: str, **kwargs):
        self.provider = provider
        if provider == "aws_bedrock":
            self._init_bedrock(**kwargs)
        elif provider == "azure_openai":
            self._init_azure_openai(**kwargs)
        else:
            raise ValueError(f"Unknown provider: {provider}")
    
    def _init_bedrock(self, region: str = "eu-central-1", model_id: str = "anthropic.claude-3-5-sonnet-20241022-v2:0"):
        """Initialize AWS Bedrock client
        
        For Claude 4.5, use: anthropic.claude-sonnet-4-5-20250929-v1:0
        Note: Check available models in your AWS region
        """
        if boto3 is None:
            raise ImportError("boto3 is required for AWS Bedrock. Install it with: pip install boto3")
        try:
            self.bedrock_runtime = boto3.client(
                'bedrock-runtime',
                region_name=region
            )
            self.model_id = model_id
            self.region = region
        except Exception as e:
            raise Exception(f"Failed to initialize AWS Bedrock: {str(e)}")
    
    def _init_azure_openai(self, endpoint: str, api_key: str, deployment: str, api_version: str):
        """Initialize Azure OpenAI client"""
        if AzureOpenAI is None:
            raise ImportError("openai is required for Azure OpenAI. Install it with: pip install openai")
        try:
            self.azure_client = AzureOpenAI(
                azure_endpoint=endpoint,
                api_key=api_key,
                api_version=api_version
            )
            self.deployment = deployment
        except Exception as e:
            raise Exception(f"Failed to initialize Azure OpenAI: {str(e)}")
    
    def evaluate(self, metric: str, user_query: str, serper_result: SerperResult, 
                 time_window: Optional[str] = None) -> Dict:
        """Evaluate using LLM judge for a specific metric"""
        
        # Build the prompt
        guardrails = JUDGE_GUARDRAILS
        prompt_template = EVALUATION_PROMPTS.get(metric)
        
        if not prompt_template:
            raise ValueError(f"Unknown metric: {metric}")
        
        # Format sources for prompt
        sources_text = "\n\nSources:\n"
        for i, source in enumerate(serper_result.sources, 1):
            sources_text += f"{i}. {source.get('title', 'N/A')}\n"
            sources_text += f"   URL: {source.get('url', 'N/A')}\n"
            sources_text += f"   Publisher: {source.get('publisher', 'N/A')}\n"
            sources_text += f"   Date: {source.get('date', 'N/A')}\n"
            sources_text += f"   Snippet: {source.get('snippet', 'N/A')}\n\n"
        
        # Build complete prompt
        full_prompt = f"""{guardrails}

{prompt_template}

User Query / Task:
{user_query}

{f"Time Window Requirement: {time_window}" if time_window else ""}

Tool Output (answer + list of sources):

Answer:
{serper_result.answer}

{sources_text}

Please evaluate and return ONLY valid JSON with keys: score (integer 1-5), reasons (list of 1-3 strings), improvements (list of 1-2 strings), flags (list of strings, can be empty).
"""
        
        # Call LLM
        if self.provider == "aws_bedrock":
            response = self._call_bedrock(full_prompt)
        elif self.provider == "azure_openai":
            response = self._call_azure_openai(full_prompt)
        else:
            raise ValueError(f"Unknown provider: {self.provider}")
        
        # Parse JSON response
        try:
            # Extract JSON from response
            json_str = response.strip()
            # Remove markdown code blocks if present
            if json_str.startswith("```json"):
                json_str = json_str[7:]
            if json_str.startswith("```"):
                json_str = json_str[3:]
            if json_str.endswith("```"):
                json_str = json_str[:-3]
            json_str = json_str.strip()
            
            result = json.loads(json_str)
            
            # Ensure required fields
            if "score" not in result:
                result["score"] = 0
            if "reasons" not in result:
                result["reasons"] = []
            if "improvements" not in result:
                result["improvements"] = []
            if "flags" not in result:
                result["flags"] = []
            
            return result
        except json.JSONDecodeError as e:
            print(f"Warning: Failed to parse JSON response: {e}")
            print(f"Response: {response}")
            return {
                "score": 0,
                "reasons": [f"Failed to parse JSON: {str(e)}"],
                "improvements": [],
                "flags": ["JSON_PARSE_ERROR"]
            }
    
    def _call_bedrock(self, prompt: str) -> str:
        """Call AWS Bedrock Claude model"""
        # Determine API format based on model ID
        if "claude-3" in self.model_id or "claude-sonnet-4-5" in self.model_id:
            # Claude 3.x or Claude 4.5 format
            body = json.dumps({
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 4096,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ]
            })
        else:
            # Legacy format for older models
            body = json.dumps({
                "prompt": f"\n\nHuman: {prompt}\n\nAssistant:",
                "max_tokens_to_sample": 4096,
                "temperature": 0.3
            })
        
        try:
            response = self.bedrock_runtime.invoke_model(
                modelId=self.model_id,
                body=body,
                contentType="application/json",
                accept="application/json"
            )
            
            response_body = json.loads(response['body'].read())
            
            # Handle different response formats
            if 'content' in response_body:
                # Claude 3.x format
                return response_body['content'][0]['text']
            elif 'completion' in response_body:
                # Legacy format
                return response_body['completion']
            else:
                raise Exception(f"Unexpected response format: {response_body}")
        except Exception as e:
            raise Exception(f"Bedrock API call failed: {str(e)}")
    
    def _call_azure_openai(self, prompt: str) -> str:
        """Call Azure OpenAI"""
        try:
            response = self.azure_client.chat.completions.create(
                model=self.deployment,
                messages=[
                    {"role": "system", "content": "You are an expert judge evaluating search results. Always respond with valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=2000
            )
            
            return response.choices[0].message.content
        except Exception as e:
            raise Exception(f"Azure OpenAI API call failed: {str(e)}")


def get_llm_provider_choice() -> Tuple[str, Dict]:
    """Ask user to choose LLM provider"""
    print("\n" + "="*60)
    print("Choose LLM Provider for Judge Evaluation")
    print("="*60)
    
    # Check available providers
    options = []
    if boto3 is not None:
        options.append("1. AWS Bedrock (Claude 4.5 from EU)")
    else:
        options.append("1. AWS Bedrock (Claude 4.5 from EU) [boto3 not installed]")
    
    if AzureOpenAI is not None:
        options.append("2. Azure OpenAI (GPT-5-chat)")
    else:
        options.append("2. Azure OpenAI (GPT-5-chat) [openai not installed]")
    
    for option in options:
        print(option)
    print("="*60)
    
    choice = input("Enter your choice (1 or 2): ").strip()
    
    if choice == "1":
        if boto3 is None:
            raise ImportError("boto3 is required for AWS Bedrock. Install it with: pip install boto3")
        
        region = input("Enter AWS region (default: eu-central-1): ").strip() or "eu-central-1"
        print("\nCommon Claude model IDs:")
        print("  - Claude 3.5 Sonnet: anthropic.claude-3-5-sonnet-20241022-v2:0")
        print("  - Claude 4.5 Sonnet: anthropic.claude-sonnet-4-5-20250929-v1:0 (if available)")
        print("  - Claude 3 Opus: anthropic.claude-3-opus-20240229-v1:0")
        model_id = input("Enter model ID (default: anthropic.claude-3-5-sonnet-20241022-v2:0): ").strip() or "anthropic.claude-3-5-sonnet-20241022-v2:0"
        return "aws_bedrock", {"region": region, "model_id": model_id}
    
    elif choice == "2":
        if AzureOpenAI is None:
            raise ImportError("openai is required for Azure OpenAI. Install it with: pip install openai")
        
        # Get credentials from environment variables
        endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "https://suvichaar916497828764.cognitiveservices.azure.com")
        api_key = os.getenv("AZURE_OPENAI_API_KEY")
        deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-5-chat")
        api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2025-01-01-preview")
        
        # If not in environment, prompt user
        if not api_key:
            api_key = input("Enter Azure OpenAI API Key: ").strip()
            if not api_key:
                raise ValueError("Azure OpenAI API key is required")
        
        print(f"\nUsing Azure OpenAI configuration:")
        print(f"  Endpoint: {endpoint}")
        print(f"  Deployment: {deployment}")
        print(f"  API Version: {api_version}")
        
        return "azure_openai", {
            "endpoint": endpoint,
            "api_key": api_key,
            "deployment": deployment,
            "api_version": api_version
        }
    
    else:
        raise ValueError("Invalid choice. Please select 1 or 2.")


def save_to_tracking_sheet(output: Dict, results: Dict, script_dir: str, 
                          provider_config: Dict, serper_result: SerperResult):
    """Save run results to CSV tracking sheet"""
    
    # CSV file path
    csv_file = os.path.join(script_dir, "serper_runs_tracking.csv")
    
    # Check if file exists to determine if we need headers
    file_exists = os.path.exists(csv_file)
    
    # Prepare row data
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # Sanitize provider_config to remove API keys
    provider_config_safe = {}
    if provider_config:
        provider_config_safe = provider_config.copy()
        if "api_key" in provider_config_safe:
            provider_config_safe["api_key"] = "***REDACTED***"
    
    row = {
        "timestamp": timestamp,
        "company": output.get("company", output.get("query", "")),
        "query": output["query"],
        "location": output.get("location", "None"),
        "tbs": output.get("tbs", "None"),
        "time_window": output.get("time_window", "None"),
        "provider": output["provider"],
        "num_sources": len(serper_result.sources),
        "freshness_score": results.get("freshness", {}).get("score", 0),
        "relevance_score": results.get("relevance", {}).get("score", 0),
        "source_quality_score": results.get("source_quality", {}).get("score", 0),
        "citation_quality_score": results.get("citation_quality", {}).get("score", 0),
        "depth_score": results.get("depth", {}).get("score", 0),
        "structure_score": results.get("structure", {}).get("score", 0),
        "factual_consistency_score": results.get("factual_consistency", {}).get("score", 0),
        "average_score": round(output["summary"]["average_score"], 2),
        "total_flags": output["summary"]["total_flags"],
        "provider_config": json.dumps(provider_config_safe) if provider_config_safe else "None"
    }
    
    # Define CSV columns
    fieldnames = [
        "timestamp", "company", "query", "location", "tbs", "time_window", "provider", "num_sources",
        "freshness_score", "relevance_score", "source_quality_score",
        "citation_quality_score", "depth_score", "structure_score",
        "factual_consistency_score", "average_score", "total_flags",
        "provider_config"
    ]
    
    # Write to CSV
    try:
        with open(csv_file, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            if not file_exists:
                writer.writeheader()
            writer.writerow(row)
        
        print(f"📊 Run tracked in CSV: {csv_file}")
        return csv_file
    except Exception as e:
        print(f"⚠️  Warning: Failed to save to tracking sheet: {e}")
        return None


def save_to_excel_tracking(output: Dict, results: Dict, script_dir: str,
                          provider_config: Dict, serper_result: SerperResult):
    """Save run results to Excel tracking sheet (optional, requires pandas)"""
    try:
        import pandas as pd
    except ImportError:
        # Excel tracking is optional, silently fail
        return None
    
    excel_file = os.path.join(script_dir, "serper_runs_tracking.xlsx")
    
    # Prepare row data
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # Sanitize provider_config to remove API keys
    provider_config_safe = {}
    if provider_config:
        provider_config_safe = provider_config.copy()
        if "api_key" in provider_config_safe:
            provider_config_safe["api_key"] = "***REDACTED***"
    
    new_row = {
        "Timestamp": timestamp,
        "Company": output.get("company", output.get("query", "")),
        "Query": output["query"],
        "Location": output.get("location", "None"),
        "TBS": output.get("tbs", "None"),
        "Time Window": output.get("time_window", "None"),
        "Provider": output["provider"],
        "Num Sources": len(serper_result.sources),
        "Freshness Score": results.get("freshness", {}).get("score", 0),
        "Relevance Score": results.get("relevance", {}).get("score", 0),
        "Source Quality Score": results.get("source_quality", {}).get("score", 0),
        "Citation Quality Score": results.get("citation_quality", {}).get("score", 0),
        "Depth Score": results.get("depth", {}).get("score", 0),
        "Structure Score": results.get("structure", {}).get("score", 0),
        "Factual Consistency Score": results.get("factual_consistency", {}).get("score", 0),
        "Average Score": round(output["summary"]["average_score"], 2),
        "Total Flags": output["summary"]["total_flags"],
        "Provider Config": json.dumps(provider_config_safe) if provider_config_safe else "None"
    }
    
    # Create DataFrame from new row
    df_new = pd.DataFrame([new_row])
    
    # Append to existing file or create new
    if os.path.exists(excel_file):
        try:
            df_existing = pd.read_excel(excel_file, engine='openpyxl')
            df_combined = pd.concat([df_existing, df_new], ignore_index=True)
        except Exception as e:
            # If reading fails, start fresh
            df_combined = df_new
    else:
        df_combined = df_new
    
    # Save to Excel
    try:
        df_combined.to_excel(excel_file, index=False, engine='openpyxl')
        print(f"📊 Run tracked in Excel: {excel_file}")
        return excel_file
    except Exception as e:
        print(f"⚠️  Warning: Failed to save to Excel tracking sheet: {e}")
        return None


def main():
    """Main function to test Serper with LLM judge for multiple companies"""
    
    # Get Serper API key
    serper_api_key = os.getenv("SERPER_API_KEY")
    if not serper_api_key:
        serper_api_key = input("Enter your Serper API key: ").strip()
    
    if not serper_api_key:
        print("Error: Serper API key is required")
        return
    
    # Initialize Serper API
    serper = SerperAPI(serper_api_key)
    
    # Get companies/queries
    print("\n" + "="*60)
    print("Serper Search with LLM Judge Evaluation - Multiple Companies")
    print("="*60)
    
    # Get companies list
    companies_input = input("\nEnter company names (comma-separated, e.g., 'apple inc, microsoft, google'): ").strip()
    if not companies_input:
        print("Error: At least one company name is required")
        return
    
    companies = [c.strip() for c in companies_input.split(",") if c.strip()]
    
    # Get location parameter
    print("\nLocation options:")
    print("1. United States")
    print("2. India")
    location_choice = input("Select location (1 or 2, default: 1): ").strip() or "1"
    
    if location_choice == "2":
        location = "India"
    else:
        location = "United States"
    
    # Get time-based search parameter
    print("\nTime-based search (tbs) options:")
    print("1. qdr:d (past day)")
    print("2. qdr:w (past week)")
    print("3. qdr:m (past month)")
    print("4. qdr:y (past year)")
    tbs_choice = input("Select time range (1-4, default: 4): ").strip() or "4"
    
    tbs_map = {
        "1": "qdr:d",
        "2": "qdr:w",
        "3": "qdr:m",
        "4": "qdr:y"
    }
    tbs = tbs_map.get(tbs_choice, "qdr:y")
    
    # Choose LLM provider (once for all companies)
    try:
        provider, provider_config = get_llm_provider_choice()
    except Exception as e:
        print(f"❌ {e}")
        return
    
    # Initialize LLM Judge (once for all companies)
    print(f"\n🤖 Initializing LLM Judge ({provider})...")
    try:
        judge = LLMJudge(provider, **provider_config)
        print("✓ LLM Judge initialized successfully")
    except Exception as e:
        print(f"❌ Failed to initialize LLM Judge: {e}")
        return
    
    # Metrics to evaluate
    metrics = ["freshness", "relevance", "source_quality", "citation_quality", 
               "depth", "structure", "factual_consistency"]
    
    script_dir = os.path.dirname(os.path.abspath(__file__))
    all_results = []
    csv_file = None  # Initialize csv_file variable
    
    # Process each company
    print(f"\n{'='*60}")
    print(f"Processing {len(companies)} company(ies) with location={location}, tbs={tbs}")
    print(f"{'='*60}")
    
    for idx, company in enumerate(companies, 1):
        print(f"\n[{idx}/{len(companies)}] Processing: {company}")
        print("-" * 60)
        
        # Build query with company name
        user_query = f"{company} inc" if "inc" not in company.lower() else company
        
        # Perform search with location and tbs parameters
        print(f"🔍 Searching for: {user_query}")
        print(f"   Location: {location}")
        print(f"   Time range: {tbs}")
        
        try:
            serper_result = serper.search(
                user_query,
                location=location,
                tbs=tbs,
                num=10  # Number of results
            )
            print(f"✓ Found {len(serper_result.sources)} sources")
            print(f"✓ Answer length: {len(serper_result.answer)} characters")
        except Exception as e:
            print(f"❌ Serper search failed: {e}")
            continue
        
        # Evaluate all metrics
        print(f"\n📊 Evaluating {len(metrics)} metrics...")
        results = {}
        
        # Convert tbs to time_window format for LLM judge
        time_window_map = {
            "qdr:d": "last 24 hours",
            "qdr:w": "last 7 days",
            "qdr:m": "last 30 days",
            "qdr:y": "last year"
        }
        time_window = time_window_map.get(tbs, "last year")
        
        for metric in metrics:
            print(f"  Evaluating {metric}...", end=" ", flush=True)
            try:
                evaluation = judge.evaluate(metric, user_query, serper_result, time_window)
                results[metric] = evaluation
                print(f"✓ Score: {evaluation['score']}/5")
            except Exception as e:
                print(f"❌ Error: {e}")
                results[metric] = {
                    "score": 0,
                    "reasons": [f"Evaluation error: {str(e)}"],
                    "improvements": [],
                    "flags": ["EVALUATION_ERROR"]
                }
        
        # Prepare output
        output = {
            "query": user_query,
            "company": company,
            "location": location,
            "tbs": tbs,
            "time_window": time_window,
            "provider": provider,
            "serper_result": {
                "answer": serper_result.answer,
                "sources": serper_result.sources,
                "num_sources": len(serper_result.sources)
            },
            "evaluations": results,
            "summary": {
                "average_score": sum(r["score"] for r in results.values()) / len(results) if results else 0,
                "total_flags": sum(len(r["flags"]) for r in results.values()) if results else 0
            }
        }
        
        # Save individual JSON file for each company
        safe_company = re.sub(r'[^\w\s-]', '', company[:30]).strip().replace(' ', '_')
        output_file = os.path.join(script_dir, f"serper_evaluation_{safe_company}_{location.replace(' ', '_')}_{tbs}.json")
        
        try:
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(output, f, indent=2, ensure_ascii=False)
            print(f"\n📄 Results saved to: {output_file}")
        except Exception as e:
            print(f"⚠️  Warning: Failed to save to {output_file}: {e}")
        
        # Save to tracking sheet
        csv_file = save_to_tracking_sheet(output, results, script_dir, provider_config, serper_result) or csv_file
        
        # Optionally save to Excel
        try:
            excel_file = save_to_excel_tracking(output, results, script_dir, provider_config, serper_result)
        except:
            pass
        
        # Store for summary
        all_results.append({
            "company": company,
            "query": user_query,
            "location": location,
            "tbs": tbs,
            "average_score": output["summary"]["average_score"],
            "total_flags": output["summary"]["total_flags"],
            "num_sources": len(serper_result.sources)
        })
        
        # Print summary for this company
        print(f"\n📈 {company} Summary:")
        print(f"   Average Score: {output['summary']['average_score']:.2f}/5")
        print(f"   Total Flags: {output['summary']['total_flags']}")
        print(f"   Sources Found: {len(serper_result.sources)}")
    
    # Print overall summary
    print(f"\n{'='*60}")
    print("OVERALL SUMMARY - All Companies")
    print(f"{'='*60}")
    print(f"Total Companies Processed: {len(all_results)}")
    print(f"Location Used: {location}")
    print(f"Time Range Used: {tbs}")
    print(f"\nCompany Results:")
    print(f"{'Company':<30} {'Avg Score':<12} {'Flags':<8} {'Sources':<10}")
    print("-" * 60)
    
    for result in all_results:
        print(f"{result['company']:<30} {result['average_score']:<12.2f} {result['total_flags']:<8} {result['num_sources']:<10}")
    
    if all_results and csv_file:
        print(f"\n📊 All results tracked in: {csv_file}")
    
    print(f"\n✅ All evaluations complete!")


if __name__ == "__main__":
    main()

