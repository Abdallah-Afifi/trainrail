from typing import Literal, TypeAlias

RunStatus: TypeAlias = Literal[
    "pending_approval",
    "queued",
    "provisioning",
    "running",
    "evaluating",
    "succeeded",
    "failed",
]

TemplateType: TypeAlias = Literal["sft", "dpo", "preference_optimization"]
BudgetTier: TypeAlias = Literal["small", "medium", "large"]
GuardrailResult: TypeAlias = Literal["pass", "warn", "block"]
ExecutorBackend: TypeAlias = Literal["local", "container", "distributed", "synthetic"]
PromotionState: TypeAlias = Literal["draft", "approved", "deprecated"]
PromotionDecision: TypeAlias = Literal["promoted", "blocked"]