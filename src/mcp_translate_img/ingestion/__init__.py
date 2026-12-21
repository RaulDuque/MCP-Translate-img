"""Ingestão segura de imagens, pastas e ZIPs (Fase 2)."""

from mcp_translate_img.ingestion.images import (
    SUPPORTED_EXTENSIONS,
    ImageInfo,
    inspect_image,
    load_rgb,
)
from mcp_translate_img.ingestion.ingest import (
    IngestedImage,
    IngestError,
    IngestResult,
    ScannedFile,
    ingest,
    scan_directory,
    scan_zip,
)
from mcp_translate_img.ingestion.paths import (
    collision_key,
    is_link_or_reparse_point,
    is_reserved_windows_name,
    validate_relative_name,
)

__all__ = [
    "SUPPORTED_EXTENSIONS",
    "ImageInfo",
    "IngestError",
    "IngestResult",
    "IngestedImage",
    "ScannedFile",
    "collision_key",
    "ingest",
    "inspect_image",
    "is_link_or_reparse_point",
    "is_reserved_windows_name",
    "load_rgb",
    "scan_directory",
    "scan_zip",
    "validate_relative_name",
]
