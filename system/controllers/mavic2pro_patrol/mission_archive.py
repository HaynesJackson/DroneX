"""Immutable local reports. The archive can be read without a running robot."""

import base64
import binascii
from datetime import datetime
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import tempfile

from grid_cells import column_label
from mission_config import merge_with_defaults, validate as validate_configuration


VERSION = 1
PAGE_SIZE = 10
RUN_ID = re.compile(r"[0-9a-f]{32}")
SUMMARY_FIELDS = ("run_id", "display_name", "completed_at", "end_reason",
                  "person_found", "duration_seconds", "coverage_percent", "search_complete")


def archive_directory():
    override = os.environ.get("DRONEX_MISSION_HISTORY_DIR")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "DroneX" / "mission-history"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "DroneX" / "mission-history"


def record_path(run_id):
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
        raise ValueError("Invalid mission identity")
    return archive_directory() / f"{run_id}.json"


def number(value, minimum=-math.inf, maximum=math.inf):
    return type(value) in (float, int) and minimum <= value <= maximum and (
        isinstance(value, int) or math.isfinite(value)
    )


def point(value, size=(2,), geographic=False):
    return (isinstance(value, (list, tuple)) and len(value) in size
            and all(number(item) for item in value)
            and (not geographic or (-90 <= value[0] <= 90 and -180 <= value[1] <= 180)))


def timestamp(value, allow_missing=False):
    if value is None and allow_missing:
        return None
    if not isinstance(value, str):
        raise ValueError("Missing report timestamp")
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("Report timestamp has no time zone")
    return result


def validate_grid(report):
    grid = report.get("grid")
    if not isinstance(grid, dict):
        raise ValueError("Missing search grid")
    rows, cols, step = (grid.get(key) for key in ("num_rows", "num_cols", "cell_size"))
    if (type(rows) is not int or type(cols) is not int
            or not 0 < rows <= 1000 or not 0 < cols <= 1000 or rows * cols > 100000
            or not number(step) or step <= 0 or grid.get("row_zero") != "south"):
        raise ValueError("Invalid search grid dimensions")
    cells = grid.get("cells")
    if not isinstance(cells, list) or len(cells) != rows * cols:
        raise ValueError("Invalid search grid cells")
    for index, cell in enumerate(cells):
        row, col = divmod(index, cols)
        if (not isinstance(cell, dict) or type(cell.get("row")) is not int or type(cell.get("col")) is not int
                or cell["row"] != row or cell["col"] != col or cell.get("id") != f"{column_label(col)}{row + 1}"
                or not point(cell.get("center_local"))):
            raise ValueError("Invalid search grid cell identity or center")
        corners = cell.get("corners_wgs84")
        if not isinstance(corners, list) or len(corners) != 4 or not all(point(p, geographic=True) for p in corners):
            raise ValueError("Invalid search grid corners")
    probabilities = report.get("probabilities")
    if probabilities is not None and (
            not isinstance(probabilities, list) or len(probabilities) != rows
            or any(not isinstance(row, list) or len(row) != cols
                   or not all(number(value, 0, 1) for value in row) for row in probabilities)):
        raise ValueError("Invalid probability grid")
    for key in ("completed_cells", "excluded_cells", "prioritized_cells", "blocked_cells"):
        values = report.get(key)
        if values is not None and (not isinstance(values, list) or any(
                not point(cell) or type(cell[0]) is not int or type(cell[1]) is not int
                or not (0 <= cell[0] < rows and 0 <= cell[1] < cols) for cell in values)):
            raise ValueError("Invalid cell identity in " + key)
    origin_x, origin_y = cells[0]["center_local"]
    return origin_x - step / 2, origin_x + (cols - .5) * step, origin_y - step / 2, origin_y + (rows - .5) * step


def validate_evidence(report, encoded, checksum):
    evidence = report.get("confirmed_detection")
    available = report.get("evidence_available")
    if type(available) is not bool or available != (encoded is not None):
        raise ValueError("Evidence availability does not match the record")
    if evidence is not None:
        if (not isinstance(evidence, dict) or not report["person_found"]
                or type(evidence.get("id")) is not int or evidence["id"] <= 0):
            raise ValueError("Invalid confirmed detection identity")
        confidence = evidence.get("confidence")
        location = evidence.get("location")
        if (confidence is not None and not number(confidence, 0, 1)
                or location not in (None, [], ()) and not point(location, (2, 3))
                or evidence.get("location_source") not in (None, "frame_capture")):
            raise ValueError("Invalid detection metadata")
        times = [evidence.get(key) for key in ("captured_at", "detected_at", "confirmed_at")]
        times = [time for time in times if time is not None]
        if not all(number(time, 0) for time in times) or times != sorted(times):
            raise ValueError("Invalid detection timestamps")
    if available:
        if evidence is None or not isinstance(encoded, str):
            raise ValueError("Missing encoded detection evidence")
        try:
            image = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as error:
            raise ValueError("Invalid encoded detection evidence") from error
        if len(image) < 4 or not image.startswith(b"\xff\xd8") or not image.endswith(b"\xff\xd9"):
            raise ValueError("Archived detection evidence is not a JPEG")
        if checksum is not None and checksum != sha256(image).hexdigest():
            raise ValueError("Archived detection evidence checksum does not match")
    elif checksum is not None:
        raise ValueError("Unexpected evidence checksum")


def validate_record(record, run_id):
    if not isinstance(record, dict) or type(record.get("version")) is not int or record["version"] != VERSION:
        raise ValueError("Unsupported mission archive format")
    report = record.get("report")
    if not isinstance(report, dict) or report.get("run_id") != run_id or report.get("mission_state") != "ended":
        raise ValueError("Mission identity mismatch")
    if not isinstance(report.get("display_name"), str) or not report["display_name"].strip():
        raise ValueError("Missing report display name")
    if report.get("mission_name") is not None and not isinstance(report["mission_name"], str):
        raise ValueError("Invalid mission name")
    completed = timestamp(report.get("completed_at"))
    started = timestamp(report.get("started_at"), allow_missing=True)
    if started is not None and started > completed:
        raise ValueError("Mission completion precedes its start")
    reason = report.get("end_reason")
    if (reason is not None and (not isinstance(reason, str) or not reason.strip())
            or type(report.get("person_found")) is not bool or report["person_found"] != (reason == "person found")):
        raise ValueError("Invalid terminal outcome")
    for key, high in (("duration_seconds", math.inf), ("coverage_percent", 100)):
        if report.get(key) is not None and not number(report[key], 0, high):
            raise ValueError("Invalid metric " + key)
    for key in ("search_complete", "search_exhausted"):
        if report.get(key) is not None and type(report[key]) is not bool:
            raise ValueError("Invalid state " + key)
    events = report.get("events")
    if events is not None and (not isinstance(events, list) or any(
            not isinstance(event, dict) or not isinstance(event.get("event"), str)
            or not number(event.get("time"), 0)
            or ("simulation_time" in event and not number(event["simulation_time"], 0))
            for event in events)):
        raise ValueError("Invalid recorded events")
    for key in ("path", "path_wgs84", "terrain_outline"):
        locations = report.get(key)
        if locations is not None and (not isinstance(locations, list)
                or (key == "terrain_outline" and len(locations) != 4)
                or not all(point(item, geographic=key != "path") for item in locations)):
            raise ValueError("Invalid " + key)
    for key in ("mission_locations", "mission_locations_local"):
        positions = report.get(key)
        if positions is not None and (not isinstance(positions, dict) or not all(
                point(item, (2,) if key == "mission_locations" else (2, 3), key == "mission_locations")
                for item in positions.values())):
            raise ValueError("Invalid " + key)
    bounds = validate_grid(report)
    reference = report.get("map_reference")
    if reference is not None and (
            not isinstance(reference, dict) or not number(reference.get("world_origin_latitude"), -90, 90)
            or not number(reference.get("world_origin_longitude"), -180, 180)
            or not number(reference.get("world_origin_altitude"))
            or reference.get("gps_coordinate_system") != "WGS84" or reference.get("world_axes") != "ENU"
            or not isinstance(reference.get("crs"), str) or not reference["crs"].strip()):
        raise ValueError("Invalid map reference")
    config = report.get("configuration")
    if not isinstance(config, dict):
        raise ValueError("Missing accepted configuration")
    normalized, errors = merge_with_defaults(config)
    if errors or normalized != config or validate_configuration(normalized, bounds):
        raise ValueError("Invalid accepted configuration")
    validate_evidence(report, record.get("evidence"), record.get("evidence_sha256"))
    return report


def read_record(run_id):
    def reject_constant(value):
        raise ValueError("Non-finite JSON value: " + value)

    def parse_number(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            reject_constant(value)
        return parsed

    with record_path(run_id).open("r", encoding="utf-8") as source:
        record = json.load(source, parse_constant=reject_constant, parse_float=parse_number)
    validate_record(record, run_id)
    return record


def publish_record(temporary, target):
    # Windows rename fails when the destination exists. POSIX rename can replace it.
    if os.name == "nt":
        os.rename(temporary, target)
    else:
        os.link(temporary, target)


def save_record(report, jpeg):
    """Publish a fully written record once using an atomic same-directory operation.

    The destination can never replace an existing report, even if two writers race.
    An unsupported filesystem fails visibly and leaves the report in memory.
    """
    run_id = report["run_id"]
    target = record_path(run_id)
    record = {"version": VERSION, "report": report,
              "evidence": base64.b64encode(jpeg).decode("ascii") if jpeg else None}
    if jpeg:
        record["evidence_sha256"] = sha256(jpeg).hexdigest()
    validate_record(record, run_id)
    encoded = json.dumps(record, allow_nan=False, separators=(",", ":"))
    record = json.loads(encoded)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                                         prefix=".pending-", delete=False) as output:
            temporary = Path(output.name)
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        try:
            publish_record(temporary, target)
        except FileExistsError:
            existing = read_record(run_id)
            if jpeg and "evidence_sha256" not in existing:
                existing["evidence_sha256"] = sha256(jpeg).hexdigest()
            if existing != record:
                raise ValueError("An archive for this mission already exists with different data")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _ordering(summary):
    return datetime.fromisoformat(summary["completed_at"]), summary["run_id"]


def _base_display_name(report):
    name = (report.get("mission_name") or "").strip()
    if name:
        return name
    # Older records may have a meaningful title but no mission_name.
    legacy = report["display_name"].strip()
    if legacy == f"Search mission {report['run_id'][:8]}":
        return "Search mission"
    return legacy


def _named_summaries(selected_report=None):
    """Assign presentation-only names oldest first, before pagination.

    Never write the archived record. Preserve original names and identities.
    Exact trimmed names share a sequence; literal suffixes cannot collide.
    """
    directory = archive_directory()
    try:
        paths = list(directory.iterdir())
    except FileNotFoundError:
        paths = []
    summaries = []
    skipped = 0

    def add(report):
        summary = {key: report.get(key) for key in SUMMARY_FIELDS}
        summary["display_name"] = _base_display_name(report)
        summaries.append(summary)

    if selected_report is not None:
        add(selected_report)
    for path in paths:
        if path.suffix != ".json" or not RUN_ID.fullmatch(path.stem):
            continue
        if selected_report is not None and path.stem == selected_report["run_id"]:
            continue
        try:
            add(read_record(path.stem)["report"])
        except (OSError, ValueError, RecursionError):
            skipped += 1

    summaries.sort(key=_ordering)
    used = set()
    next_suffix = {}
    for entry in summaries:
        base = entry["display_name"]
        title = base
        if title in used:
            suffix = next_suffix.get(base, 2)
            title = f"{base} ({suffix})"
            while title in used:
                suffix += 1
                title = f"{base} ({suffix})"
            next_suffix[base] = suffix + 1
        used.add(title)
        entry["display_name"] = title
    return summaries, skipped


def list_reports(before=None):
    summaries, skipped = _named_summaries()
    if before is not None:
        boundary = _ordering(before)
        summaries = [entry for entry in summaries if _ordering(entry) < boundary]
    summaries.reverse()
    return summaries[:PAGE_SIZE], len(summaries) > PAGE_SIZE, skipped


def display_report(report):
    """Present the same title as history, including on direct report links."""
    summaries, _ = _named_summaries(selected_report=report)
    title = next(entry["display_name"] for entry in summaries if entry["run_id"] == report["run_id"])
    return {**report, "display_name": title}


def evidence_bytes(record, evidence_id):
    evidence = record["report"].get("confirmed_detection")
    if not isinstance(evidence, dict) or str(evidence.get("id")) != evidence_id or not record.get("evidence"):
        return None
    try:
        return base64.b64decode(record["evidence"], validate=True)
    except binascii.Error as error:
        raise ValueError("Archived snapshot is damaged") from error
