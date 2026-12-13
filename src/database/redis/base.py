from types import UnionType
from typing import Any, Union, cast, get_args, get_origin

from loguru import logger
from pydantic import BaseModel, SecretStr, TypeAdapter

from core.cryptographer import Cryptographer
from redis.asyncio import Redis


class BaseRedisRepository[T]:
    model: type[BaseModel] | None = None
    adapter: TypeAdapter | None = None

    expiry: int = 3600

    exclude: set[str] | None = None
    include: set[str] | None = None

    _secret_fields: set[str] = set()

    _any_adapter = TypeAdapter(Any)

    __slots__ = (
        "_redis",
        "_crypto",
    )

    def __init__(self, redis: Redis, crypto: Cryptographer):
        self._redis = redis
        self._crypto = crypto

        if not self.model and not self.adapter:
            raise ValueError("Either model or adapter should be provided!")

    @property
    def client(self):
        return self._redis

    def _is_secret_field(self, field_name: str) -> bool:
        if field_name in self._secret_fields:
            return True

        if not self.model:
            return False

        field_info = self.model.model_fields.get(field_name)
        if not field_info:
            return False

        annotation = field_info.annotation

        if get_origin(annotation) in {Union, UnionType}:
            return SecretStr in get_args(annotation)

        return annotation is SecretStr

    def _encrypt_fields(self, data_dict: dict):
        for k, v in data_dict.items():
            if v is not None and self._is_secret_field(k):
                if isinstance(v, SecretStr):
                    data_dict[k] = self._crypto.encrypt(str(v.get_secret_value()))
                else:
                    data_dict[k] = self._crypto.encrypt(str(v))

    def _decrypt_fields(self, data_dict: dict):
        for k, v in data_dict.items():
            if v is not None and self._is_secret_field(k):
                data_dict[k] = self._crypto.decrypt(str(v))

    def _prepare_to_cache(self, data: T) -> bytes:
        if self.model and not isinstance(data, BaseModel):
            raise TypeError("RedisRepo with provided model should take a BaseModel subclass only")

        if self.model and isinstance(data, BaseModel):
            data_dict = data.model_dump(
                mode="python",
                exclude=self.exclude,
                include=self.include,
            )
        elif self.adapter:
            data_dict = self.adapter.dump_python(data)

        if isinstance(data_dict, dict):
            self._encrypt_fields(data_dict)

        return self._any_adapter.dump_json(data_dict)

    def _validate_from_cache(self, cached_value: bytes | bytearray | str) -> T:
        raw_data = self._any_adapter.validate_json(cached_value)

        if isinstance(raw_data, dict):
            self._decrypt_fields(raw_data)

        if self.model:
            return cast(T, self.model.model_validate(raw_data))
        if self.adapter:
            return cast(T, self.adapter.validate_python(raw_data))

        raise TypeError("Either model or adapter should be provided!")

    async def get(self, key: str) -> T | None:
        raw = await self._redis.get(key)
        if not raw:
            return None
        try:
            return self._validate_from_cache(raw)
        except Exception as e:
            logger.exception("Fail to get key {} from cache: {}", key, e)
            await self.delete(key)
            return None

    def serialize(self, data: T) -> bytes:
        return self._prepare_to_cache(data)

    async def set_payload(self, key: str, payload: bytes):
        await self._redis.set(
            name=key,
            value=payload,
            ex=self.expiry,
        )

        logger.info("Cached key {}", key)

    async def set_cache(self, key: str, data: T):
        await self.set_payload(key, self._prepare_to_cache(data))

    async def rpush(self, key: str, *datas: T):
        to_cache_data = [self._prepare_to_cache(data) for data in datas]

        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.rpush(key, *to_cache_data)
            pipe.expire(key, self.expiry)
            await pipe.execute()

        logger.debug("RPUSH key {}", key)

    async def drain(self, key: str) -> list[T]:
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.lrange(key, 0, -1)
            pipe.delete(key)
            raw_list = (await pipe.execute())[0]

        try:
            return [self._validate_from_cache(v) for v in raw_list]
        except Exception as e:
            logger.exception("Error validate model from redis cache: {}", e)
            return []

    async def lrange(
        self,
        key: str,
        start: int = 0,
        end: int = -1,
    ) -> list[T]:
        raw_list = await self._redis.lrange(key, start, end)
        try:
            return [self._validate_from_cache(v) for v in raw_list]
        except Exception as e:
            await self.delete(key)
            logger.exception("Error validate model from redis cache: {}", e)
        return []

    async def llen(self, key: str) -> int:
        return await self._redis.llen(key)

    async def delete(self, key: str):
        return await self._redis.delete(key)

    async def exist(self, key: str):
        return bool(await self._redis.exists(key))

    async def scan_keys(self, pattern: str) -> list[str]:
        return [key async for key in self._redis.scan_iter(match=pattern, count=100)]
