"""Scenario definition: the only thing a user can change about the city."""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, ConfigDict, Field


class Scenario(BaseModel):
    """A set of interventions applied on top of the baseline city.

    An empty scenario *is* the baseline.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    closed_roads: tuple[int, ...] = Field(
        default=(), max_length=40, description="Road ids closed to motor traffic, both directions."
    )
    new_stations: tuple[int, ...] = Field(
        default=(), max_length=4, description="Node ids where the metro line gets a new station."
    )
    school_shift_min: int = Field(
        default=0, ge=-60, le=60, description="Shift of the school day, in minutes."
    )
    service_centers: tuple[int, ...] = Field(
        default=(), max_length=6, description="Node ids of additional service centres."
    )
    headways_min: dict[str, float] = Field(
        default_factory=dict, description="Headway override per transit line id, in minutes."
    )

    @property
    def is_baseline(self) -> bool:
        return self == Scenario()

    def key(self) -> str:
        """Stable identifier, used for caching results."""
        canonical = self.model_copy(
            update={
                "closed_roads": tuple(sorted(set(self.closed_roads))),
                "service_centers": tuple(sorted(set(self.service_centers))),
                "headways_min": dict(sorted(self.headways_min.items())),
            }
        )
        return hashlib.sha256(canonical.model_dump_json().encode()).hexdigest()[:16]
