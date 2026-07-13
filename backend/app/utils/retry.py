import asyncio
import time
import functools
from typing import Callable, Any, Type, Tuple, Union
from app.utils.logger import setup_logger

logger = setup_logger("retry_util")

def retry_async(
    exceptions: Union[Type[Exception], Tuple[Type[Exception], ...]],
    tries: int = 5,
    delay: float = 1.0,
    backoff: float = 2.0,
    max_delay: float = 30.0
) -> Callable:
    """
    Decorator for retrying async operations with exponential backoff.
    """
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            _tries, _delay = tries, delay
            while _tries > 1:
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    logger.warning(
                        f"Exception caught in {func.__name__}: {str(e)}. "
                        f"Retrying in {_delay:.2f} seconds...",
                        extra={"function": func.__name__, "tries_left": _tries - 1}
                    )
                    await asyncio.sleep(_delay)
                    _tries -= 1
                    _delay = min(_delay * backoff, max_delay)
            # Last attempt, let exception bubble up
            return await func(*args, **kwargs)
        return wrapper
    return decorator

def retry_sync(
    exceptions: Union[Type[Exception], Tuple[Type[Exception], ...]],
    tries: int = 5,
    delay: float = 1.0,
    backoff: float = 2.0,
    max_delay: float = 30.0
) -> Callable:
    """
    Decorator for retrying synchronous operations with exponential backoff.
    """
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            _tries, _delay = tries, delay
            while _tries > 1:
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    logger.warning(
                        f"Exception caught in {func.__name__}: {str(e)}. "
                        f"Retrying in {_delay:.2f} seconds...",
                        extra={"function": func.__name__, "tries_left": _tries - 1}
                    )
                    time.sleep(_delay)
                    _tries -= 1
                    _delay = min(_delay * backoff, max_delay)
            return func(*args, **kwargs)
        return wrapper
    return decorator
