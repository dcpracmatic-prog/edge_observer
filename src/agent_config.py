"""
Agent-Specific Configuration Registry & Feature Switches.
Allows runtime customization and feature toggling per agent / area independently.
"""

from __future__ import annotations
from typing import Dict, Any, Optional, Set
from pydantic import BaseModel, Field
from src.telemetry_schema import ActionStrategy


class AgentConfig(BaseModel):
    agent_id: str
    area: str = "default"
    enabled: bool = True

    # Feature switches
    enable_swar_friction: bool = True
    enable_l3_compression: bool = True
    enable_llm_controller: bool = True
    enable_text_observe_guardrail: bool = True
    enable_saturation_alert: bool = True

    # Parameter overrides per agent / area
    max_noise_threshold: float = Field(default=0.65, ge=0.0, le=1.0)
    allowed_strategies: Set[ActionStrategy] = Field(
        default_factory=lambda: {
            ActionStrategy.DIRECT_EXECUTION,
            ActionStrategy.INTERCALAR_INTERVALOS,
            ActionStrategy.REDUCIR_CONCURRENCIA,
            ActionStrategy.PARALELIZAR_EN_CHUNKS,
            ActionStrategy.MIGRAR_A_BATCH,
            ActionStrategy.BLOQUEAR,
        }
    )
    custom_parameters: Dict[str, Any] = Field(default_factory=dict)


class AgentConfigRegistry:
    """
    Registry for managing per-agent configurations dynamically.
    Falls back to area-level or default settings.
    """

    def __init__(self):
        self._configs: Dict[str, AgentConfig] = {}
        self._area_defaults: Dict[str, AgentConfig] = {}
        self._global_default = AgentConfig(agent_id="default", area="default")

    def register_config(self, config: AgentConfig) -> None:
        self._configs[config.agent_id] = config

    def set_area_default(self, area: str, config: AgentConfig) -> None:
        self._area_defaults[area] = config

    def get_config(self, agent_id: str, area: Optional[str] = None) -> AgentConfig:
        if agent_id in self._configs:
            return self._configs[agent_id]

        if area and area in self._area_defaults:
            cfg = self._area_defaults[area].model_copy()
            cfg.agent_id = agent_id
            return cfg

        cfg = self._global_default.model_copy()
        cfg.agent_id = agent_id
        if area:
            cfg.area = area
        return cfg

    def update_agent_switches(
        self,
        agent_id: str,
        area: Optional[str] = None,
        **switches: Any,
    ) -> AgentConfig:
        cfg = self.get_config(agent_id, area=area).model_copy(deep=True)
        for key, val in switches.items():
            if hasattr(cfg, key):
                setattr(cfg, key, val)
        self.register_config(cfg)
        return cfg

    def list_configs(self) -> Dict[str, AgentConfig]:
        return dict(self._configs)


# Global singleton registry
default_registry = AgentConfigRegistry()
