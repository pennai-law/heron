"""Course configuration loader and validator.

This module provides a centralized way to load course-specific configuration
from a YAML file, making the bot portable across different courses.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

# Default config file location (project root)
CONFIG_FILE = Path(__file__).parent.parent / "course_config.yaml"


class ConfigValidationError(Exception):
    """Raised when config validation fails."""
    pass


@dataclass
class CourseInfo:
    """Course information."""
    name: str
    short_name: str
    subject_area: str
    institution: str = ""


@dataclass
class BotIdentity:
    """Bot identity and personality."""
    name: str
    slash_command: str
    backstory: str
    capabilities: List[str]
    thinking_messages: List[str]


@dataclass
class Prompts:
    """System prompts for the LLM."""
    with_materials: str
    general_knowledge: str
    out_of_scope_disclaimer: str


@dataclass
class UILabels:
    """UI labels for slash command responses."""
    assistant_title: str
    status_title: str
    commands_title: str
    weekly_report_title: str
    export_title: str


@dataclass
class ExamCutoff:
    """Exam cutoff — bot stops answering after this time."""
    enabled: bool
    dt: Any  # datetime object
    timezone_name: str
    message: str


@dataclass
class Defaults:
    """Default settings that can be overridden by env vars."""
    pinecone_index_name: str
    rate_limit_per_day: int = 50
    similarity_threshold: float = 0.75
    max_chunks: int = 5


@dataclass
class CourseConfig:
    """Complete course configuration."""
    course: CourseInfo
    bot: BotIdentity
    prompts: Prompts
    categories: Dict[str, List[str]]
    ui: UILabels
    defaults: Defaults
    exam_cutoff: Optional[ExamCutoff] = None

    @property
    def formatted_prompts(self) -> Prompts:
        """Get prompts with course info placeholders filled in."""
        return Prompts(
            with_materials=self.prompts.with_materials.format(
                course_name=self.course.name,
                subject_area=self.course.subject_area,
            ),
            general_knowledge=self.prompts.general_knowledge.format(
                course_name=self.course.name,
                subject_area=self.course.subject_area,
            ),
            out_of_scope_disclaimer=self.prompts.out_of_scope_disclaimer.format(
                course_name=self.course.name,
                subject_area=self.course.subject_area,
            ),
        )


def _validate_required(data: dict, path: str, required_keys: List[str]):
    """Validate that required keys exist in a dict."""
    for key in required_keys:
        if key not in data:
            raise ConfigValidationError(f"Missing required key: {path}.{key}")


def _load_raw_config(config_path: Path = CONFIG_FILE) -> dict:
    """Load raw YAML config file."""
    if not config_path.exists():
        raise ConfigValidationError(
            f"Config file not found: {config_path}\n"
            "Run 'python scripts/setup.py' to create one, or copy from course_config.example.yaml"
        )

    with open(config_path) as f:
        return yaml.safe_load(f)


def load_config(config_path: Path = CONFIG_FILE) -> CourseConfig:
    """
    Load and validate course configuration.

    Args:
        config_path: Path to course_config.yaml

    Returns:
        Validated CourseConfig object

    Raises:
        ConfigValidationError: If config is invalid or missing
    """
    data = _load_raw_config(config_path)

    # Validate top-level sections
    _validate_required(data, "root", ["course", "bot", "prompts", "categories"])

    # Parse course info
    course_data = data["course"]
    _validate_required(course_data, "course", ["name", "short_name", "subject_area"])
    course = CourseInfo(
        name=course_data["name"],
        short_name=course_data["short_name"],
        subject_area=course_data["subject_area"],
        institution=course_data.get("institution", ""),
    )

    # Parse bot identity
    bot_data = data["bot"]
    _validate_required(bot_data, "bot", ["name", "slash_command", "backstory", "capabilities"])
    bot = BotIdentity(
        name=bot_data["name"],
        slash_command=bot_data["slash_command"],
        backstory=bot_data["backstory"],
        capabilities=bot_data["capabilities"],
        thinking_messages=bot_data.get("thinking_messages", [
            "Let me look into that...",
            "Checking the course materials...",
            "Good question! Let me see...",
        ]),
    )

    # Parse prompts
    prompts_data = data["prompts"]
    _validate_required(prompts_data, "prompts",
                       ["with_materials", "general_knowledge", "out_of_scope_disclaimer"])
    prompts = Prompts(
        with_materials=prompts_data["with_materials"],
        general_knowledge=prompts_data["general_knowledge"],
        out_of_scope_disclaimer=prompts_data["out_of_scope_disclaimer"],
    )

    # Parse categories
    categories = data["categories"]
    if not categories or not isinstance(categories, dict):
        raise ConfigValidationError("categories must be a non-empty dict")

    # Parse UI labels with auto-generated defaults
    ui_data = data.get("ui", {})
    short = course.short_name
    ui = UILabels(
        assistant_title=ui_data.get("assistant_title", f"{short} Teaching Assistant"),
        status_title=ui_data.get("status_title", f"{short} Teaching Assistant Status"),
        commands_title=ui_data.get("commands_title", f"{short} Teaching Assistant Commands"),
        weekly_report_title=ui_data.get("weekly_report_title", f"Weekly {short} Bot Report"),
        export_title=ui_data.get("export_title", f"{short} Teaching Assistant Analytics Export"),
    )

    # Parse defaults
    defaults_data = data.get("defaults", {})
    # Generate default index name from short_name if not specified
    default_index = f"{course.short_name.lower().replace(' ', '-')}-materials"
    defaults = Defaults(
        pinecone_index_name=defaults_data.get("pinecone_index_name", default_index),
        rate_limit_per_day=defaults_data.get("rate_limit_per_day", 50),
        similarity_threshold=defaults_data.get("similarity_threshold", 0.75),
        max_chunks=defaults_data.get("max_chunks", 5),
    )

    # Parse exam cutoff (optional)
    exam_cutoff = None
    cutoff_data = data.get("exam_cutoff")
    if cutoff_data and cutoff_data.get("enabled", False):
        from datetime import datetime as dt
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(cutoff_data["timezone"])
        naive_dt = dt.fromisoformat(cutoff_data["datetime"])
        aware_dt = naive_dt.replace(tzinfo=tz)
        exam_cutoff = ExamCutoff(
            enabled=True,
            dt=aware_dt,
            timezone_name=cutoff_data["timezone"],
            message=cutoff_data.get(
                "message",
                "I'm unavailable during the exam period. Good luck!",
            ),
        )

    return CourseConfig(
        course=course,
        bot=bot,
        prompts=prompts,
        categories=categories,
        ui=ui,
        defaults=defaults,
        exam_cutoff=exam_cutoff,
    )


# Singleton config instance
_config: Optional[CourseConfig] = None


def get_config() -> CourseConfig:
    """
    Get the loaded course config (singleton).

    Returns:
        CourseConfig instance

    Raises:
        ConfigValidationError: If config file is missing or invalid
    """
    global _config
    if _config is None:
        _config = load_config()
    return _config


def reload_config() -> CourseConfig:
    """
    Force reload of config (useful for testing).

    Returns:
        Fresh CourseConfig instance
    """
    global _config
    _config = None
    return get_config()
