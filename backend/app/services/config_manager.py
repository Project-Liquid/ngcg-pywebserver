"""Store dashboard configurations on the server.

Configurations are JSON files in ``data/configurations``. Names are restricted
to a small safe character set so a browser cannot read or write arbitrary
filesystem paths.
"""

import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path

from app.paths import CONFIGURATIONS_DIR, safe_child

logger = logging.getLogger(__name__)

MAX_CONFIG_BYTES = 2 * 1024 * 1024
NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class ConfigError(RuntimeError):
    """Raised when a configuration cannot be read or written."""


def normalize_name(name: str) -> str:
    """Validate a configuration name and return it without ``.json``."""
    value = name.strip()
    if value.lower().endswith(".json"):
        value = value[:-5]
    if not NAME_PATTERN.fullmatch(value):
        raise ValueError(
            "Configuration name must start with a letter or number and contain "
            "only letters, numbers, dots, dashes, and underscores"
        )
    return value


class ConfigStore:
    """Read and write dashboard configurations."""

    def __init__(self, directory: Path | None = None):
        self.directory = (
            Path(directory) if directory is not None else CONFIGURATIONS_DIR
        )

    def list_configs(self) -> list[dict]:
        """List saved configurations, newest first."""
        if not self.directory.exists():
            return []

        configs = []
        for path in self.directory.iterdir():
            if not path.is_file() or path.suffix.lower() != ".json":
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            configs.append(
                {
                    "name": path.stem,
                    "filename": path.name,
                    "size": stat.st_size,
                    "modified": datetime.fromtimestamp(
                        stat.st_mtime, tz=UTC
                    ).isoformat().replace("+00:00", "Z"),
                }
            )

        configs.sort(key=lambda item: item["modified"], reverse=True)
        return configs

    def resolve(self, name: str) -> Path:
        """Return the safe path for a configuration name."""
        normalized = normalize_name(name)
        return safe_child(self.directory, f"{normalized}.json", {".json"})

    def load(self, name: str) -> dict:
        """Load one configuration."""
        path = self.resolve(name)
        if not path.is_file():
            raise FileNotFoundError(name)

        try:
            content = path.read_text(encoding="utf-8")
            config = json.loads(content)
        except (OSError, json.JSONDecodeError) as error:
            raise ConfigError(f"Could not read {name}: {error}") from error

        if not isinstance(config, dict):
            raise ConfigError(f"{name} does not contain a JSON object")
        return config

    def save(self, name: str, config: dict) -> dict:
        """Save one configuration, replacing an existing file atomically."""
        path = self.resolve(name)
        if not isinstance(config, dict):
            raise ConfigError("Configuration must be a JSON object")

        shapes = config.get("shapes")
        if shapes is not None and not isinstance(shapes, list):
            raise ConfigError("Configuration 'shapes' must be a list")

        try:
            content = json.dumps(config, indent=2, ensure_ascii=False) + "\n"
        except (TypeError, ValueError) as error:
            raise ConfigError(f"Configuration is not valid JSON: {error}") from error

        encoded = content.encode("utf-8")
        if len(encoded) > MAX_CONFIG_BYTES:
            raise ConfigError("Configuration is too large")

        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.tmp")
        try:
            temporary.write_bytes(encoded)
            temporary.replace(path)
        except OSError as error:
            raise ConfigError(f"Could not save {name}: {error}") from error
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

        logger.info("Saved configuration %s", path.name)
        return {
            "name": path.stem,
            "filename": path.name,
            "size": len(encoded),
        }

    def delete(self, name: str) -> bool:
        """Delete a configuration. Returns ``False`` when it did not exist."""
        path = self.resolve(name)
        try:
            path.unlink()
        except FileNotFoundError:
            return False
        except OSError as error:
            raise ConfigError(f"Could not delete {name}: {error}") from error

        logger.info("Deleted configuration %s", path.name)
        return True


config_store = ConfigStore()
