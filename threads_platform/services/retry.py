"""
Retry utility with exponential backoff for API calls.
Used for Threads API publish operations.
"""
import asyncio
import logging
from typing import TypeVar, Callable, Awaitable, Optional
from functools import wraps

logger = logging.getLogger(__name__)

T = TypeVar("T")


async def retry_with_backoff(
    func: Callable[..., Awaitable[T]],
    *args,
    max_retries: int = 3,
    base_delay: float = 2.0,
    backoff_factor: float = 2.0,
    **kwargs,
) -> T:
    """
    Execute an async function with exponential backoff retry.

    Args:
        func: Async function to call
        *args: Positional arguments for func
        max_retries: Maximum number of retry attempts (default: 3)
        base_delay: Initial delay in seconds (default: 2.0)
        backoff_factor: Multiplier for delay after each retry (default: 2.0)
        **kwargs: Keyword arguments for func

    Returns:
        Result of the function call

    Raises:
        Last exception encountered after exhausting retries
    """
    last_exception = None
    delay = base_delay

    for attempt in range(1, max_retries + 1):
        try:
            return await func(*args, **kwargs)
        except Exception as e:
            last_exception = e
            if attempt < max_retries:
                logger.warning(
                    f"Attempt {attempt}/{max_retries} failed: {e}. "
                    f"Retrying in {delay:.1f}s..."
                )
                await asyncio.sleep(delay)
                delay *= backoff_factor
            else:
                logger.error(
                    f"All {max_retries} attempts failed. Last error: {e}"
                )

    raise last_exception  # type: ignore[misc]


def retryable(max_retries: int = 3, base_delay: float = 2.0, backoff_factor: float = 2.0):
    """
    Decorator version of retry_with_backoff for async functions.
    """
    def decorator(func: Callable[..., Awaitable[T]]):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            return await retry_with_backoff(
                func, *args,
                max_retries=max_retries,
                base_delay=base_delay,
                backoff_factor=backoff_factor,
                **kwargs,
            )
        return wrapper
    return decorator