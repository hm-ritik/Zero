import time

from redis import Redis

from app.core.config import settings


def main() -> None:
    redis = Redis.from_url(settings().redis_url)
    while True:  # jobs arrive in Phase 5
        redis.set("heartbeat:worker", int(time.time()), ex=30)
        time.sleep(10)


if __name__ == "__main__":
    main()
