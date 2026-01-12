"""
Example usage of Serper LLM Judge

This script demonstrates how to use the Serper LLM Judge programmatically.
"""

from serper_llm_judge import SerperAPI, LLMJudge
import os

def example_usage():
    """Example of how to use Serper LLM Judge programmatically"""
    
    # Initialize Serper API
    serper_api_key = os.getenv("SERPER_API_KEY", "your-serper-api-key")
    serper = SerperAPI(serper_api_key)
    
    # Perform search
    query = "What are the latest developments in AI in 2025?"
    print(f"Searching for: {query}")
    
    serper_result = serper.search(query)
    print(f"Found {len(serper_result.sources)} sources")
    print(f"Answer preview: {serper_result.answer[:200]}...")
    
    # Choose LLM provider - Option 1: AWS Bedrock
    # judge = LLMJudge(
    #     provider="aws_bedrock",
    #     region="eu-central-1",
    #     model_id="anthropic.claude-3-5-sonnet-20241022-v2:0"
    # )
    
    # Choose LLM provider - Option 2: Azure OpenAI
    # Get credentials from environment variables
    azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "https://suvichaar916497828764.cognitiveservices.azure.com")
    azure_api_key = os.getenv("AZURE_OPENAI_API_KEY")
    azure_deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-5-chat")
    azure_api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2025-01-01-preview")
    
    if not azure_api_key:
        print("Error: Azure OpenAI credentials not found in environment variables")
        print("Please set: AZURE_OPENAI_API_KEY")
        print("Optional: AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_DEPLOYMENT, AZURE_OPENAI_API_VERSION")
        return
    
    judge = LLMJudge(
        provider="azure_openai",
        endpoint=azure_endpoint,
        api_key=azure_api_key,
        deployment=azure_deployment,
        api_version=azure_api_version
    )
    
    # Evaluate one metric as example
    print("\nEvaluating Relevance...")
    evaluation = judge.evaluate(
        metric="relevance",
        user_query=query,
        serper_result=serper_result,
        time_window="last 30 days"
    )
    
    print(f"Score: {evaluation['score']}/5")
    print(f"Reasons: {evaluation['reasons']}")
    print(f"Improvements: {evaluation['improvements']}")
    if evaluation['flags']:
        print(f"Flags: {evaluation['flags']}")


if __name__ == "__main__":
    example_usage()

