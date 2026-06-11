"""
Test script: publish a simple text post to Threads.
Usage:
    export THREADS_ACCESS_TOKEN="your_token_here"
    python3 test_post.py "Your test post text"

No database required — uses env variable directly.
"""
import asyncio
import os
import sys

from services.threads_client import ThreadsClient


async def test_text_post(text: str):
    """Publish a text post and print result."""
    token = os.environ.get("THREADS_ACCESS_TOKEN")
    if not token:
        print("❌ No access token found. Set THREADS_ACCESS_TOKEN env variable")
        print("   export THREADS_ACCESS_TOKEN='your_token'")
        sys.exit(1)

    print(f"✅ Token found: ...{token[-20:]}")

    client = ThreadsClient(token)
    try:
        print("🚀 Creating container...")
        container_id = await client.create_text_container(text)
        print(f"  Container ID: {container_id}")

        print("🚀 Publishing...")
        threads_post_id = await client.publish_container(container_id)
        print(f"✅ Published! Threads Post ID: {threads_post_id}")

        # Fetch post details
        post = await client.get_post(threads_post_id)
        print(f"  Permalink: {post.get('permalink', 'N/A')}")

        return threads_post_id
    except Exception as e:
        print(f"❌ Failed: {e}")
        raise
    finally:
        await client.close()


if __name__ == "__main__":
    text = " ".join(sys.argv[1:]) or "Testing Threads API Platform via test_post.py 🚀 #Shopify #Ecommerce"
    result = asyncio.run(test_text_post(text))
    print(f"\nDone: {result}")