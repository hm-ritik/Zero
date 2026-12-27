import os
import time

from redis import Redis


def main() -> None:
    redis = Redis.from_url(os.environ["REDIS_URL"])
    while True:  # sandboxed judging arrives in Phase 5; nothing is executed yet
        redis.set("heartbeat:judge", int(time.time()), ex=30)
        time.sleep(10)


if __name__ == "__main__":
    main()
