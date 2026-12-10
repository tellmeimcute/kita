from pydantic import Field, model_validator

from .base import BaseConfig


class BroadcastConfig(BaseConfig, env_prefix="BROADCAST_"):
    batch_size: int = Field(20, ge=1, le=500)
    concurrency: int = Field(10, ge=1, le=100)
    max_claims: int = Field(3, ge=1, le=10)

    takeover_lease_seconds: float = Field(120.0, ge=1)
    pending_grace_seconds: float = Field(60.0, ge=1)
    sweep_interval_seconds: float = Field(120.0, ge=1)
    recovery_batch_size: int = Field(100, ge=1, le=1000)
    heartbeat_interval_seconds: float = Field(15.0, ge=1)

    poll_interval_seconds: float = Field(1.0, ge=0.05)
    max_idle_seconds: float = Field(5.0, ge=0.05)
    retry_backoff_seconds: float = Field(2.0, ge=0)
    abort_min_samples: int = Field(5, ge=1)
    max_transient_rounds: int = Field(5, ge=1, le=100)
    max_transient_pause_seconds: float = Field(60.0, ge=0)

    @model_validator(mode="after")
    def _check_lease_relations(self) -> "BroadcastConfig":
        if self.heartbeat_interval_seconds >= self.takeover_lease_seconds:
            raise ValueError(
                "BROADCAST_HEARTBEAT_INTERVAL_SECONDS must stay below "
                "BROADCAST_TAKEOVER_LEASE_SECONDS, otherwise a live worker is taken over"
            )

        if self.max_transient_pause_seconds > self.takeover_lease_seconds:
            raise ValueError(
                "BROADCAST_MAX_TRANSIENT_PAUSE_SECONDS must not exceed "
                "BROADCAST_TAKEOVER_LEASE_SECONDS: the run loop pauses without heartbeating"
            )

        if self.abort_min_samples > self.batch_size:
            raise ValueError(
                "BROADCAST_ABORT_MIN_SAMPLES must fit into BROADCAST_BATCH_SIZE, "
                "otherwise a systemic failure never reaches the abort threshold"
            )

        return self
