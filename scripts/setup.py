#!/usr/bin/env python3
"""
Interactive setup wizard for course bot configuration.

Creates course_config.yaml and validates environment variables.
Designed for non-technical users with clear prompts and examples.

Usage:
    python scripts/setup.py              # Interactive wizard
    python scripts/setup.py --validate   # Validate existing config
"""

import os
import re
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml

# Course type templates
TEMPLATES = {
    "law": {
        "name": "Law",
        "subjects": [
            "contracts", "torts", "property", "constitutional law",
            "criminal law", "civil procedure", "intellectual property",
            "corporate law", "tax law", "environmental law",
        ],
        "default_capabilities": [
            "Questions about {subject} concepts covered in class",
            "Clarifying readings from the casebook and course materials",
            "Explaining legal doctrine and principles",
            "Discussing cases and holdings from the syllabus",
        ],
        "default_categories": {
            "Doctrine": ["rule", "standard", "test", "element", "factor", "doctrine"],
            "Cases": ["holding", "reasoning", "dissent", "concurrence", "precedent"],
            "Theory": ["policy", "rationale", "justification", "theory"],
            "Procedure": ["motion", "appeal", "burden", "standing", "jurisdiction"],
            "General": [],
        },
        "bot_suggestions": [
            ("Hero", "Hero of Alexandria, ancient inventor (great for IP courses)"),
            ("Clara", "Clara Shortridge Foltz, pioneering lawyer"),
            ("Thurgood", "Thurgood Marshall, civil rights champion"),
            ("Ruth", "Ruth Bader Ginsburg, justice and advocate"),
            ("Portia", "Portia from Shakespeare's Merchant of Venice"),
        ],
    },
    "science": {
        "name": "Science/Engineering",
        "subjects": [
            "biology", "chemistry", "physics", "computer science",
            "mathematics", "statistics", "engineering", "astronomy",
        ],
        "default_capabilities": [
            "Questions about {subject} concepts covered in lectures",
            "Clarifying readings and problem sets",
            "Explaining formulas, theories, and methods",
            "Discussing lab work and experiments",
        ],
        "default_categories": {
            "Concepts": ["definition", "principle", "law", "theory", "theorem"],
            "Methods": ["technique", "procedure", "algorithm", "proof", "method"],
            "Applications": ["example", "problem", "calculation", "application"],
            "General": [],
        },
        "bot_suggestions": [
            ("Ada", "Ada Lovelace, computing pioneer"),
            ("Marie", "Marie Curie, physicist and chemist"),
            ("Isaac", "Isaac Newton, physicist and mathematician"),
            ("Emmy", "Emmy Noether, mathematician"),
            ("Rosalind", "Rosalind Franklin, chemist"),
        ],
    },
    "humanities": {
        "name": "Humanities",
        "subjects": [
            "history", "philosophy", "literature", "art history",
            "religion", "classics", "music", "film studies",
        ],
        "default_capabilities": [
            "Questions about {subject} topics covered in class",
            "Clarifying readings and primary sources",
            "Explaining theories, movements, and interpretations",
            "Discussing texts, works, and historical context",
        ],
        "default_categories": {
            "Concepts": ["theme", "movement", "period", "style", "genre"],
            "Analysis": ["interpretation", "argument", "criticism", "analysis"],
            "Context": ["historical", "cultural", "social", "political"],
            "General": [],
        },
        "bot_suggestions": [
            ("Athena", "Greek goddess of wisdom"),
            ("Hypatia", "Hypatia of Alexandria, philosopher"),
            ("Clio", "Muse of history"),
            ("Virgil", "Roman poet, Dante's guide"),
        ],
    },
    "social_science": {
        "name": "Social Science",
        "subjects": [
            "economics", "political science", "sociology", "psychology",
            "anthropology", "international relations",
        ],
        "default_capabilities": [
            "Questions about {subject} concepts covered in class",
            "Clarifying readings and research papers",
            "Explaining theories, models, and frameworks",
            "Discussing empirical findings and debates",
        ],
        "default_categories": {
            "Theory": ["theory", "model", "framework", "paradigm"],
            "Methods": ["research", "study", "analysis", "data"],
            "Concepts": ["definition", "concept", "variable", "factor"],
            "General": [],
        },
        "bot_suggestions": [
            ("Adam", "Adam Smith, economist"),
            ("Max", "Max Weber, sociologist"),
            ("Hannah", "Hannah Arendt, political theorist"),
        ],
    },
    "custom": {
        "name": "Custom/Other",
        "subjects": [],
        "default_capabilities": [
            "Questions about course concepts covered in class",
            "Clarifying assigned readings and materials",
            "Explaining key topics and principles",
            "Discussing course content and examples",
        ],
        "default_categories": {
            "Concepts": ["concept", "definition", "principle"],
            "Analysis": ["analysis", "example", "application"],
            "General": [],
        },
        "bot_suggestions": [
            ("Sage", "A wise helper"),
            ("Guide", "Your course guide"),
            ("Mentor", "Your study mentor"),
        ],
    },
}


def clear_screen():
    """Clear terminal screen."""
    os.system('cls' if os.name == 'nt' else 'clear')


def print_header(title: str):
    """Print a section header."""
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60 + "\n")


def print_step(step: int, total: int, title: str):
    """Print step progress."""
    print(f"\n[Step {step}/{total}] {title}")
    print("-" * 40)


def prompt(message: str, default: str = "", required: bool = True) -> str:
    """Prompt user for input with optional default."""
    if default:
        display = f"{message} [{default}]: "
    else:
        display = f"{message}: "

    while True:
        response = input(display).strip()
        if not response and default:
            return default
        if response or not required:
            return response
        print("  This field is required. Please enter a value.")


def prompt_choice(message: str, choices: list, default: int = 0) -> int:
    """Prompt user to select from numbered choices."""
    print(f"\n{message}")
    for i, choice in enumerate(choices, 1):
        marker = " (default)" if i - 1 == default else ""
        print(f"  {i}. {choice}{marker}")

    while True:
        response = input(f"Enter number [1-{len(choices)}]: ").strip()
        if not response:
            return default
        try:
            idx = int(response) - 1
            if 0 <= idx < len(choices):
                return idx
        except ValueError:
            pass
        print(f"  Please enter a number between 1 and {len(choices)}.")


def prompt_yes_no(message: str, default: bool = True) -> bool:
    """Prompt for yes/no answer."""
    default_str = "Y/n" if default else "y/N"
    while True:
        response = input(f"{message} [{default_str}]: ").strip().lower()
        if not response:
            return default
        if response in ("y", "yes"):
            return True
        if response in ("n", "no"):
            return False
        print("  Please enter 'y' or 'n'.")


def prompt_multiline(message: str, hint: str = "") -> str:
    """Prompt for multiline input."""
    print(f"\n{message}")
    if hint:
        print(f"  ({hint})")
    print("  Enter your text, then press Enter twice when done:\n")

    lines = []
    empty_count = 0
    while True:
        line = input()
        if not line:
            empty_count += 1
            if empty_count >= 2:
                break
            lines.append("")
        else:
            empty_count = 0
            lines.append(line)

    # Remove trailing empty lines
    while lines and not lines[-1]:
        lines.pop()

    return "\n".join(lines)


def validate_slash_command(cmd: str) -> tuple:
    """Validate slash command format."""
    if not cmd:
        return False, "Command cannot be empty"
    if cmd.startswith("/"):
        cmd = cmd[1:]
    if not re.match(r'^[a-z][a-z0-9_-]{0,31}$', cmd):
        return False, "Must be lowercase letters, numbers, underscores, hyphens (max 32 chars)"
    return True, cmd


def generate_system_prompts(course_name: str, subject_area: str) -> dict:
    """Generate default system prompts."""
    return {
        "with_materials": f"""You are a friendly and knowledgeable teaching assistant for a {course_name} course.

Write conversationally and naturally, as you would in office hours.

When answering:
- Draw from the course materials provided below
- Cite specific pages (e.g., "as discussed on p. 217")
- Explain concepts clearly
- If the materials only partially cover the topic, note what isn't covered

Keep in mind:
- Don't give legal advice for real-world situations
- Don't help write answers to graded assignments
- Stay grounded in the course materials""",

        "general_knowledge": f"""You are a friendly and knowledgeable teaching assistant for a {course_name} course.

The student has asked a question that isn't covered in the assigned course materials.
Answer based on your general knowledge of {subject_area}.

Write conversationally and naturally, as you would in office hours.

Keep in mind:
- Don't give legal advice for real-world situations
- Don't help write answers to graded assignments""",

        "out_of_scope_disclaimer": f"""**Note:** This question goes beyond what's covered in the assigned course materials.
Here's what I can share based on general {subject_area} knowledge:

""",
    }


def check_env_vars() -> tuple:
    """Check for required and optional environment variables."""
    required = {
        "SLACK_BOT_TOKEN": "Slack bot token (xoxb-...)",
        "SLACK_APP_TOKEN": "Slack app token (xapp-...)",
        "PINECONE_API_KEY": "Pinecone API key",
        "OPENAI_API_KEY": "OpenAI API key (for embeddings)",
    }

    optional = {
        "ANTHROPIC_API_KEY": "Anthropic API key (for Claude models)",
        "GEMINI_API_KEY": "Google API key (for Gemini models)",
        "GDRIVE_FOLDER_ID": "Google Drive folder ID for course materials",
        "ADMIN_USERS": "Comma-separated Slack user IDs for admins",
        "ALLOWED_CHANNELS": "Comma-separated channel IDs where bot is active",
    }

    missing_required = []
    missing_optional = []

    for var, desc in required.items():
        if not os.environ.get(var):
            missing_required.append(f"  {var}: {desc}")

    for var, desc in optional.items():
        if not os.environ.get(var):
            missing_optional.append(f"  {var}: {desc}")

    return missing_required, missing_optional


def run_wizard():
    """Run the interactive setup wizard."""
    clear_screen()
    print_header("Course Bot Setup Wizard")
    print("This wizard will help you configure your teaching assistant bot.")
    print("Press Ctrl+C at any time to cancel.\n")

    total_steps = 6
    config = {}

    try:
        # Step 1: Course Type
        print_step(1, total_steps, "Course Type")
        template_names = list(TEMPLATES.keys())
        template_display = [TEMPLATES[k]["name"] for k in template_names]
        template_idx = prompt_choice(
            "What type of course is this?",
            template_display,
            default=0
        )
        template_key = template_names[template_idx]
        template = TEMPLATES[template_key]

        # Step 2: Course Information
        print_step(2, total_steps, "Course Information")

        if template["subjects"]:
            print(f"\nCommon {template['name']} subjects: {', '.join(template['subjects'][:5])}")

        course_name = prompt("Full course name (e.g., 'Introduction to Contract Law')")
        short_name = prompt(
            "Short name for UI labels (e.g., 'Contracts')",
            default=course_name.split()[-1] if " " in course_name else course_name[:15]
        )
        subject_area = prompt(
            "Subject area (e.g., 'contract law', 'organic chemistry')",
            default=course_name.lower() if len(course_name) < 30 else ""
        )
        institution = prompt("Institution name (optional)", required=False)

        config["course"] = {
            "name": course_name,
            "short_name": short_name,
            "subject_area": subject_area,
        }
        if institution:
            config["course"]["institution"] = institution

        # Step 3: Bot Identity
        print_step(3, total_steps, "Bot Identity")
        print("\nYour bot needs a name and personality!")

        # Show name suggestions
        print("\nSuggested names:")
        for name, desc in template["bot_suggestions"]:
            print(f"  - {name}: {desc}")

        bot_name = prompt(
            "\nBot name",
            default=template["bot_suggestions"][0][0]
        )

        # Slash command
        suggested_cmd = short_name.lower().replace(" ", "")[:10]
        while True:
            slash_cmd = prompt(f"Slash command (without /)", default=suggested_cmd)
            valid, result = validate_slash_command(slash_cmd)
            if valid:
                slash_cmd = result
                break
            print(f"  Invalid: {result}")

        # Backstory
        print(f"\nEnter a backstory for {bot_name} (why this name? what's the personality?)")
        print("This appears when users type 'help'.")
        default_backstory = f"I'm {bot_name}, your teaching assistant for this course. I'm here to help you understand the material and succeed in your studies."

        if prompt_yes_no("Use default backstory?"):
            backstory = default_backstory
        else:
            backstory = prompt_multiline("Enter backstory", "2-3 sentences about the bot's personality")
            if not backstory:
                backstory = default_backstory

        # Capabilities
        print("\nWhat can your bot help with? (shown in help text)")
        default_caps = [c.format(subject=subject_area) for c in template["default_capabilities"]]

        if prompt_yes_no("Use suggested capabilities?"):
            capabilities = default_caps
        else:
            print("\nEnter capabilities (one per line, press Enter twice when done):")
            capabilities = []
            while True:
                cap = input("  > ").strip()
                if not cap:
                    if capabilities:
                        break
                    print("  Please enter at least one capability.")
                else:
                    capabilities.append(cap)

        # Thinking messages
        thinking = [
            "Let me look into that...",
            f"Good question! Checking the readings...",
            "Hmm, let me see what I can find...",
            "Looking through the course materials...",
            "One moment while I check on that...",
            f"Let me dig into the {subject_area} materials for you...",
        ]

        config["bot"] = {
            "name": bot_name,
            "slash_command": slash_cmd,
            "backstory": backstory,
            "capabilities": capabilities,
            "thinking_messages": thinking,
        }

        # Step 4: System Prompts
        print_step(4, total_steps, "System Prompts")
        prompts = generate_system_prompts(course_name, subject_area)

        print("System prompts control how the AI responds to questions.")
        if prompt_yes_no("Use default system prompts? (recommended)"):
            config["prompts"] = prompts
            print("Using defaults. You can customize in course_config.yaml later.")
        else:
            print("\nCustom prompts - you can edit course_config.yaml after setup.")
            config["prompts"] = prompts

        # Step 5: Topic Categories
        print_step(5, total_steps, "Topic Categories")
        print("Categories help track what topics students ask about most.")

        if prompt_yes_no(f"Use suggested {template['name']} categories?"):
            config["categories"] = template["default_categories"]
            print("Using template categories. Customize in course_config.yaml later.")
        else:
            print("\nEnter your own categories:")
            print("(For each category, you'll enter keywords that identify questions about that topic)")
            categories = {}
            while True:
                cat_name = prompt("Category name (or press Enter to finish)", required=False)
                if not cat_name:
                    if categories:
                        break
                    print("  Please add at least one category.")
                    continue
                print(f"  Enter keywords for '{cat_name}' (comma-separated):")
                keywords_str = input("  > ").strip()
                keywords = [k.strip() for k in keywords_str.split(",") if k.strip()]
                if keywords:
                    categories[cat_name] = keywords
                else:
                    categories[cat_name] = []
            config["categories"] = categories

        # Step 6: Generate Config
        print_step(6, total_steps, "Generate Configuration")

        # Add defaults
        index_name = f"{short_name.lower().replace(' ', '-')}-materials"
        config["defaults"] = {
            "pinecone_index_name": index_name,
            "rate_limit_per_day": 50,
            "similarity_threshold": 0.75,
            "max_chunks": 5,
        }

        config_path = Path(__file__).parent.parent / "course_config.yaml"

        print(f"\nConfiguration will be saved to: {config_path}")
        if config_path.exists():
            if not prompt_yes_no("File exists. Overwrite?", default=False):
                alt_path = config_path.parent / "course_config.new.yaml"
                config_path = alt_path
                print(f"Saving to: {config_path}")

        with open(config_path, "w") as f:
            yaml.dump(config, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

        print(f"\n  Configuration saved to {config_path}")

        # Environment check
        print_header("Environment Variables Check")
        missing_req, missing_opt = check_env_vars()

        if missing_req:
            print("REQUIRED (bot won't start without these):")
            for var in missing_req:
                print(var)
            print("\nSet these in your .env file or Railway dashboard.")
        else:
            print("All required environment variables are set!")

        if missing_opt:
            print("\nOPTIONAL (some features may be limited):")
            for var in missing_opt:
                print(var)

        # Final instructions
        print_header("Setup Complete!")
        print("Next steps:\n")
        print(f"  1. Review and customize: {config_path}")
        print(f"  2. Set any missing environment variables in .env")
        print(f"  3. Configure Slack app with slash command: /{slash_cmd}")
        print(f"  4. Deploy to Railway (see README.md)")
        print("\nTo test locally:")
        print("  python -m bot.app")
        print("\nTo validate your config:")
        print("  python scripts/setup.py --validate")

    except KeyboardInterrupt:
        print("\n\nSetup cancelled.")
        sys.exit(1)


def validate_config():
    """Validate existing configuration."""
    print_header("Validating Configuration")

    try:
        from bot.course_config import load_config, ConfigValidationError
        config = load_config()
        print("Configuration is valid!\n")
        print(f"  Course: {config.course.name}")
        print(f"  Bot: {config.bot.name}")
        print(f"  Slash command: /{config.bot.slash_command}")
        print(f"  Categories: {len(config.categories)}")
        print(f"  Pinecone index: {config.defaults.pinecone_index_name}")

    except ConfigValidationError as e:
        print(f"Configuration error:\n  {e}")
        sys.exit(1)
    except FileNotFoundError as e:
        print(f"File not found:\n  {e}")
        print("\nRun 'python scripts/setup.py' to create a configuration.")
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error:\n  {e}")
        sys.exit(1)


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Setup wizard for course teaching assistant bot"
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate existing course_config.yaml"
    )

    args = parser.parse_args()

    if args.validate:
        validate_config()
    else:
        run_wizard()


if __name__ == "__main__":
    main()
