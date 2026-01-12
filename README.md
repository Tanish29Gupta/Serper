# Serper API Testing with LLM-as-a-Judge

This tool tests Serper API search results and evaluates them using LLM-as-a-Judge methodology based on 7 key metrics.

## Features

- 🔍 **Serper API Integration**: Performs Google search via Serper API
- 🤖 **LLM Judge Evaluation**: Evaluates results using 7 metrics:
  - Freshness (1-5)
  - Relevance (1-5)
  - Source Quality (1-5)
  - Citation Quality (1-5)
  - Depth (1-5)
  - Structure (1-5)
  - Factual Consistency (1-5)
- ☁️ **Multiple LLM Providers**: Supports both AWS Bedrock (Claude 4.5) and Azure OpenAI (GPT-5-chat)
- 📊 **Run Tracking**: Automatically tracks all runs in CSV/Excel sheet with parameters and scores

## Installation

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Configure AWS credentials (if using AWS Bedrock):
```bash
aws configure
```

## Usage

### Basic Usage

```bash
python serper_llm_judge.py
```

The script will:
1. Ask for your Serper API key (or use `SERPER_API_KEY` environment variable)
2. Ask for your search query
3. Optionally ask for time window requirement
4. Ask you to choose LLM provider (AWS Bedrock or Azure OpenAI)
5. Perform search and evaluation
6. Save results to JSON file
7. Automatically append run to tracking sheet (CSV/Excel)

### Environment Variables

Create a `.env` file in the Serper directory:

```bash
# Copy example file
cp .env.example .env

# Edit .env and add your credentials
```

Or set environment variables directly:

**Required:**
- `SERPER_API_KEY`: Your Serper API key (optional, will be prompted if not set)

**For Azure OpenAI:**
- `AZURE_OPENAI_API_KEY`: Azure OpenAI API key (required for Azure provider)
- `AZURE_OPENAI_ENDPOINT`: Azure OpenAI endpoint (optional, has default)
- `AZURE_OPENAI_DEPLOYMENT`: Deployment name (default: gpt-5-chat)
- `AZURE_OPENAI_API_VERSION`: API version (default: 2025-01-01-preview)

**For AWS Bedrock:**
- Configure using `aws configure` command
- Or set `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`

**Security Note:** Never commit `.env` file or files with API keys to Git! The `.gitignore` file is configured to exclude sensitive files.

### LLM Provider Options

#### Option 1: AWS Bedrock (Claude 4.5 from EU)
- Region: eu-central-1 (default, can be customized)
- Model: anthropic.claude-3-5-sonnet-20241022-v2:0 (default, can be customized)

#### Option 2: Azure OpenAI (GPT-5-chat)
- Pre-configured with provided credentials
- Endpoint: https://suvichaar916497828764.cognitiveservices.azure.com
- Deployment: gpt-5-chat
- API Version: 2025-01-01-preview

## Output

The script generates multiple output files:

### 1. Individual JSON Results
A JSON file for each run with:
- Original query and time window
- Serper search results (answer and sources)
- Detailed evaluations for all 7 metrics
- Summary with average score and total flags

### 2. Tracking Sheet (CSV/Excel)
Automatically tracks all runs in `serper_runs_tracking.csv` (and optionally `serper_runs_tracking.xlsx` if pandas is installed).

Each row contains:
- **Timestamp**: When the run was executed
- **Query**: Search query used
- **Time Window**: Time window requirement (if any)
- **Provider**: LLM provider used (aws_bedrock or azure_openai)
- **Num Sources**: Number of sources found
- **All 7 Scores**: Individual scores for each metric (freshness, relevance, source_quality, citation_quality, depth, structure, factual_consistency)
- **Average Score**: Overall average score
- **Total Flags**: Number of flags raised
- **Provider Config**: JSON string of provider configuration

This allows you to:
- Compare runs across different queries
- Track performance over time
- Analyze which parameters yield better scores
- Export to Excel for advanced analysis

**Note**: For Excel export, install optional dependencies:
```bash
pip install pandas openpyxl
```

Example output structure:
```json
{
  "query": "your search query",
  "time_window": "last 30 days",
  "serper_result": {
    "answer": "...",
    "sources": [...],
    "num_sources": 10
  },
  "evaluations": {
    "freshness": {
      "score": 4,
      "reasons": ["..."],
      "improvements": ["..."],
      "flags": []
    },
    ...
  },
  "summary": {
    "average_score": 3.8,
    "total_flags": 2
  }
}
```

## Evaluation Metrics

Each metric is scored 1-5:

1. **Freshness**: How well sources match time window requirements
2. **Relevance**: How well answer matches the query
3. **Source Quality**: Authority and credibility of sources
4. **Citation Quality**: Whether citations support claims
5. **Depth**: Thoroughness and insightfulness
6. **Structure**: Clarity and organization
7. **Factual Consistency**: Accuracy and absence of hallucinations

## Tracking Sheet Format

The tracking CSV file (`serper_runs_tracking.csv`) will have columns:

| timestamp | query | time_window | provider | num_sources | freshness_score | relevance_score | source_quality_score | citation_quality_score | depth_score | structure_score | factual_consistency_score | average_score | total_flags | provider_config |
|-----------|-------|-------------|----------|-------------|-----------------|-----------------|----------------------|------------------------|-------------|-----------------|---------------------------|---------------|-------------|-----------------|
| 2025-01-15 10:30:45 | AI developments 2025 | last 30 days | azure_openai | 10 | 4 | 5 | 4 | 3 | 4 | 5 | 4 | 4.14 | 1 | {...} |

Each run appends a new row, making it easy to track and compare multiple evaluations.

## Notes

- The LLM judge uses strict guardrails to ensure fair evaluation
- All evaluations are based only on provided sources and snippets
- Flags are raised for missing citations, contradictions, etc.
- Tracking sheet is automatically created and appended to on each run
- CSV tracking works without any additional dependencies
- Excel export requires pandas and openpyxl (optional)

## Security

- **Never commit API keys to Git!** The `.gitignore` file excludes:
  - `.env` files
  - `serper_runs_tracking.csv` and `.xlsx` (may contain API keys)
  - Evaluation JSON files
  
- API keys are automatically redacted (`***REDACTED***`) in tracking sheets
- Always use environment variables or `.env` files for credentials
- Keep your `.env` file secure and never share it

