from html import escape
from io import StringIO
import re
from urllib.parse import quote
import pandas as pd
import requests
import streamlit as st

try:
    import altair as alt
except Exception:  # pragma: no cover
    alt = None

SHEET_ID = "17PlF8hjbYEzNpj41cxEUNcavmdK0hts_LsgrG4K9A2M"
DEFAULT_GID = "0"
OFFICE_LOOKUP_SHEET = "รหัสและที่ทำการ"
ADMIN_PASSWORD = "1234"
OFFICE_PASSWORD = "1234"

PROVINCE_PREFIX_MAP: dict[str, str] = {
    "38": "บึงกาฬ",
    "39": "หนองบัวลำภู",
    "40": "ขอนแก่น",
    "41": "อุดรธานี",
    "42": "เลย",
    "43": "หนองคาย",
    "44": "มหาสารคาม",
    "46": "กาฬสินธุ์",
}

PROVINCE_NAME_TO_PREFIX: dict[str, str] = {
    name.strip(): prefix for prefix, name in PROVINCE_PREFIX_MAP.items()
}

PROVINCE_PASTEL_COLORS: dict[str, str] = {
    "บึงกาฬ": "#eef6ff",
    "หนองบัวลำภู": "#eefbf4",
    "ขอนแก่น": "#fff4eb",
    "อุดรธานี": "#f4efff",
    "เลย": "#fff0f6",
    "หนองคาย": "#eefbfa",
    "มหาสารคาม": "#fef9e7",
    "กาฬสินธุ์": "#f2f4ff",
    "อื่นๆ": "#f8fafc",
}

RANK_GRADIENT_COLORS: list[str] = [
    "#f28b82",
    "#f6a68d",
    "#f8be8a",
    "#fad390",
    "#f7e59c",
    "#d8e89e",
    "#b6e3b5",
    "#8fd3b6",
    "#a8d5c2",
]

SUMMARY_SPECS: list[tuple[str, list[str], str, str]] = [
    ("ค่าบำเหน็จ", ["ค่าบำเหน็จ", "บำเหน็จ"], "pastel-blue", "บาท"),
    ("ค่าตอบแทนพิเศษ", ["ค่าตอบแทนพิเศษ", "ตอบแทนพิเศษ"], "pastel-mint", "บาท"),
    (
        "ค่าขนส่งถุงรถยนต์",
        ["ค่าขนส่งถุง(รถยนต์)", "ค่าขนส่งถุง (รถยนต์)", "ค่าขนส่งถุงรถยนต์", "ขนส่งถุงรถยนต์"],
        "pastel-peach",
        "บาท",
    ),
    (
        "ค่า ผช.ต่อเดือนประมาณ",
        [
            "ค่า ผช.ต่อเดือน(ประมาณ)",
            "ค่า ผช.ต่อเดือน (ประมาณ)",
            "ค่า ผช.ต่อเดือนประมาณ",
            "ค่า ผช.ต่อเดือน",
            "ผช.ต่อเดือน",
            "ค่า ผช.นำจ่าย",
            "ผช.นำจ่าย",
        ],
        "pastel-lavender",
        "บาท",
    ),
]

st.set_page_config(
    page_title="ข้อมูล ปณอ. แต่ละที่ทำการ",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def get_admin_username() -> str:
    auth_cfg = st.secrets.get("auth", {})
    return str(
        auth_cfg.get("admin_username")
        or st.secrets.get("admin_username")
        or "admin"
    ).strip()


def _make_unique_columns(raw_cols: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    result: list[str] = []
    for idx, col in enumerate(raw_cols):
        base = str(col).strip()
        if not base:
            base = f"คอลัมน์_{idx + 1}"
        count = seen.get(base, 0) + 1
        seen[base] = count
        result.append(base if count == 1 else f"{base}_{count}")
    return result


def normalize_table(raw_df: pd.DataFrame) -> pd.DataFrame:
    if raw_df is None or raw_df.empty:
        return pd.DataFrame()

    df = raw_df.copy().fillna("")
    df.columns = [str(c).strip() for c in df.columns]

    unnamed_count = sum(c.startswith("Unnamed:") for c in df.columns)
    if len(df.columns) > 0 and (unnamed_count / len(df.columns)) >= 0.5:
        header_row = [str(x).strip() for x in df.iloc[0].tolist()]
        df = df.iloc[1:].reset_index(drop=True)
        df.columns = _make_unique_columns(header_row)
    else:
        df.columns = _make_unique_columns(list(df.columns))

    non_empty_mask = df.apply(
        lambda row: any(str(v).strip() != "" for v in row), axis=1
    )
    df = df[non_empty_mask].reset_index(drop=True)
    return df


@st.cache_data(show_spinner="กำลังดึงข้อมูลจาก Google Sheets...")
def load_sheet_via_csv(sheet_id: str, gid: str, cache_bust: int) -> pd.DataFrame:
    url = (
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/export"
        f"?format=csv&gid={gid}&v={cache_bust}"
    )
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    resp.encoding = "utf-8"

    raw_df = pd.read_csv(StringIO(resp.text), dtype=str, keep_default_na=False)
    return normalize_table(raw_df)


@st.cache_data(show_spinner="กำลังดึงข้อมูลชีตรายชื่อที่ทำการ...")
def load_lookup_via_csv(sheet_id: str, sheet_name: str, cache_bust: int) -> pd.DataFrame:
    encoded_name = quote(sheet_name)
    url = (
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq"
        f"?tqx=out:csv&sheet={encoded_name}&v={cache_bust}"
    )
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    resp.encoding = "utf-8"

    raw_df = pd.read_csv(StringIO(resp.text), dtype=str, keep_default_na=False)
    return normalize_table(raw_df)


@st.cache_data(show_spinner="กำลังดึงข้อมูลผ่าน Service Account...")
def load_sheet_via_service_account(
    sheet_id: str, worksheet_name: str, cache_bust: int
) -> pd.DataFrame:
    import gspread
    from google.oauth2.service_account import Credentials

    scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    creds = Credentials.from_service_account_info(
        dict(st.secrets["gcp_service_account"]), scopes=scopes
    )
    client = gspread.authorize(creds)
    sh = client.open_by_key(sheet_id)
    ws = sh.worksheet(worksheet_name) if worksheet_name else sh.sheet1
    values = ws.get_all_values()
    if not values:
        return pd.DataFrame()

    header = _make_unique_columns(values[0])
    rows = values[1:]
    padded_rows = [
        (r + [""] * (len(header) - len(r)))[: len(header)] for r in rows
    ]
    raw_df = pd.DataFrame(padded_rows, columns=header, dtype=str)
    return normalize_table(raw_df)


def load_lookup_dataframe(
    use_service_account: bool, lookup_sheet_name: str, cache_bust: int
) -> tuple[pd.DataFrame, str]:
    sheet_title = lookup_sheet_name.strip() or OFFICE_LOOKUP_SHEET
    try:
        if use_service_account:
            df = load_sheet_via_service_account(SHEET_ID, sheet_title, cache_bust)
        else:
            df = load_lookup_via_csv(SHEET_ID, sheet_title, cache_bust)
        return df, ""
    except Exception as exc:
        return pd.DataFrame(), str(exc)


def find_code_column(df: pd.DataFrame) -> str | None:
    priority_candidates = [
        "รหัส ปณ.",
        "รหัสไปรษณีย์",
        "รหัสที่ทำการ",
        "รหัส",
        "postcode",
        "postal_code",
        "code",
        "zip",
    ]
    col_map = {str(c).strip().lower(): c for c in df.columns}
    for candidate in priority_candidates:
        found = col_map.get(candidate.lower())
        if found is not None:
            return found
    if len(df.columns) >= 2:
        return df.columns[1]
    return None


def find_office_name_column(df: pd.DataFrame) -> str | None:
    priority_candidates = [
        "ปณอ.",
        "ชื่อที่ทำการ",
        "ที่ทำการ",
        "ชื่อ ปณอ.",
        "ชื่อหน่วยงาน",
        "office_name",
        "name",
    ]
    col_map = {str(c).strip().lower(): c for c in df.columns}
    for candidate in priority_candidates:
        found = col_map.get(candidate.lower())
        if found is not None:
            return found
    if len(df.columns) >= 4:
        return df.columns[3]
    if len(df.columns) >= 2:
        return df.columns[1]
    return None


def build_code_name_map(
    lookup_df: pd.DataFrame, main_df: pd.DataFrame, code_col: str
) -> dict[str, str]:
    code_to_name: dict[str, str] = {}

    if lookup_df is not None and not lookup_df.empty:
        l_code_col = find_code_column(lookup_df) or lookup_df.columns[0]
        l_name_col = find_office_name_column(lookup_df)
        if l_name_col and l_name_col != l_code_col:
            for _, row in lookup_df.iterrows():
                code_val = str(row[l_code_col]).strip()
                name_val = str(row[l_name_col]).strip()
                if code_val and name_val and code_val not in code_to_name:
                    code_to_name[code_val] = name_val

    m_name_col = find_office_name_column(main_df)
    if m_name_col and m_name_col != code_col and code_col in main_df.columns:
        for _, row in main_df.iterrows():
            code_val = str(row[code_col]).strip()
            name_val = str(row[m_name_col]).strip()
            if code_val and name_val and code_val not in code_to_name:
                code_to_name[code_val] = name_val

    return code_to_name


def match_office_in_lookup(
    lookup_df: pd.DataFrame, user_code: str
) -> tuple[bool, str, str]:
    target = str(user_code).strip()
    if lookup_df is None or lookup_df.empty or not target:
        return False, target, ""

    code_col = find_code_column(lookup_df) or lookup_df.columns[0]
    name_col = find_office_name_column(lookup_df)
    series = lookup_df[code_col].astype(str).str.strip()

    exact = lookup_df[series == target]
    if not exact.empty:
        matched_code = str(exact.iloc[0][code_col]).strip()
        office_name = (
            str(exact.iloc[0][name_col]).strip()
            if name_col and name_col != code_col
            else ""
        )
        return True, matched_code, office_name

    return False, target, ""


def is_province_office_code(code: str, office_name: str = "") -> bool:
    cleaned = str(code).strip()
    if cleaned.isdigit() and len(cleaned) == 5 and cleaned.endswith("000"):
        return cleaned[:2] in PROVINCE_PREFIX_MAP
    name_clean = str(office_name).strip()
    if name_clean and cleaned[:2] in PROVINCE_PREFIX_MAP:
        prov_name = PROVINCE_PREFIX_MAP[cleaned[:2]]
        if name_clean in (prov_name, f"จังหวัด{prov_name}", f"ปณจ.{prov_name}"):
            return True
    return False


def match_province_login(
    username: str, lookup_df: pd.DataFrame
) -> tuple[bool, str, str, str]:
    raw = str(username).strip()
    if not raw:
        return False, "", "", ""

    if raw in PROVINCE_PREFIX_MAP:
        return True, raw, raw, PROVINCE_PREFIX_MAP[raw]

    cleaned_name = re.sub(r"^จังหวัด\s*", "", raw).strip()
    if cleaned_name in PROVINCE_NAME_TO_PREFIX:
        prefix = PROVINCE_NAME_TO_PREFIX[cleaned_name]
        return True, prefix, prefix, cleaned_name

    if raw.isdigit() and len(raw) == 5 and raw.endswith("000"):
        prefix = raw[:2]
        if prefix in PROVINCE_PREFIX_MAP:
            found_exact, matched_code, office_name = match_office_in_lookup(
                lookup_df, raw
            )
            if not found_exact or is_province_office_code(matched_code, office_name):
                return True, raw, prefix, PROVINCE_PREFIX_MAP[prefix]

    return False, "", "", ""


def get_office_name_from_lookup(
    lookup_df: pd.DataFrame, user_code: str, fallback_df: pd.DataFrame
) -> str:
    found, _, office_name = match_office_in_lookup(lookup_df, user_code)
    if found and office_name:
        return office_name

    fb_name_col = find_office_name_column(fallback_df)
    if fb_name_col and not fallback_df.empty:
        val = str(fallback_df.iloc[0][fb_name_col]).strip()
        if val:
            return val
    return ""


def filter_office_rows(
    df: pd.DataFrame, code_col: str, user_code: str
) -> pd.DataFrame:
    target = str(user_code).strip()
    series = df[code_col].astype(str).str.strip()

    exact = df[series == target]
    if not exact.empty:
        return exact

    if target.isdigit() and len(target) == 5:
        return df[series.str.startswith(target)]

    return df.iloc[0:0]


def filter_province_rows(
    df: pd.DataFrame, code_col: str, prefix: str
) -> pd.DataFrame:
    target_prefix = str(prefix).strip()[:2]
    if not target_prefix:
        return df.iloc[0:0]
    series = df[code_col].astype(str).str.strip()
    return df[series.str.startswith(target_prefix)]


def _simplify_col_name(name: str) -> str:
    return re.sub(r"[\s\(\)\[\]\.\-_]+", "", str(name).lower())


def find_matching_column(df: pd.DataFrame, keywords: list[str]) -> str | None:
    simplified_cols = [(c, _simplify_col_name(c)) for c in df.columns]
    for kw in keywords:
        skw = _simplify_col_name(kw)
        for orig, s in simplified_cols:
            if s == skw:
                return orig
    for kw in keywords:
        skw = _simplify_col_name(kw)
        for orig, s in simplified_cols:
            if skw and skw in s:
                return orig
    return None


def _is_closed_or_dissolved_status(raw: object) -> bool:
    text = re.sub(r"\s+", " ", str(raw).strip())
    if not text:
        return False
    return (
        "ปิดชั่วคราว" in text
        or "ยุบเลิก" in text
        or bool(re.search(r"(^|[\s/,(])ยุบ", text))
    )


def _is_normal_status(raw: object) -> bool:
    text = re.sub(r"\s+", " ", str(raw).strip())
    if not text or _is_closed_or_dissolved_status(text):
        return False
    return text == "ปกติ" or (
        text.startswith("ปกติ") and not text.startswith("ไม่ปกติ")
    )


def filter_active_expense_rows(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    status_col = find_matching_column(df, ["สถานะ ปณอ.", "สถานะปณอ", "สถานะ"])
    if not status_col or status_col not in df.columns:
        return df
    normal_mask = df[status_col].map(_is_normal_status)
    return df[normal_mask]


def _normalize_period_unit(unit_text: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(unit_text).strip())
    if not cleaned:
        return ""
    m = re.match(r"^(\d+)\s*วัน$", cleaned)
    if m:
        return f"{m.group(1)} วัน"
    return cleaned


def _split_amount_and_unit(raw_val: object) -> tuple[str, str]:
    text = str(raw_val).strip()
    if not text:
        return "", ""
    m = re.match(r"^\s*([-+]?\d+(?:,\d{3})*(?:\.\d+)?)\s*/\s*(.+?)\s*$", text)
    if m:
        return m.group(1).strip(), _normalize_period_unit(m.group(2))
    return text, ""


def format_display_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df

    display_df = df.copy()
    target_cols = [
        col
        for col in display_df.columns
        if _simplify_col_name(re.sub(r"_\d+$", "", str(col))) == "ค่าผชนำจ่าย"
    ]
    if not target_cols:
        matched = find_matching_column(display_df, ["ค่า ผช.นำจ่าย", "ผช.นำจ่าย"])
        if matched:
            target_cols = [matched]

    rename_map: dict[str, str] = {}
    for col in target_cols:
        units: list[str] = []
        new_vals: list[str] = []
        for val in display_df[col]:
            amount, unit = _split_amount_and_unit(val)
            new_vals.append(amount)
            if unit:
                units.append(unit)
        display_df[col] = new_vals

        if units:
            common_unit = pd.Series(units).mode().iloc[0]
            base_header = re.sub(r"_\d+$", "", str(col)).strip()
            suffix = f"_{col.rsplit('_', 1)[1]}" if re.search(r"_\d+$", str(col)) else ""
            candidate_name = f"{base_header} {common_unit}{suffix}"
            if candidate_name not in display_df.columns or candidate_name == col:
                rename_map[col] = candidate_name

    if rename_map:
        display_df = display_df.rename(columns=rename_map)

    return display_df


def count_office_status(df: pd.DataFrame) -> tuple[int, int]:
    if df is None or df.empty:
        return 0, 0

    status_col = find_matching_column(df, ["สถานะ ปณอ.", "สถานะปณอ", "สถานะ"])
    if not status_col or status_col not in df.columns:
        return 0, 0

    normal_count = 0
    closed_or_dissolved_count = 0

    for raw in df[status_col]:
        text = re.sub(r"\s+", " ", str(raw).strip())
        if not text:
            continue

        if _is_closed_or_dissolved_status(text):
            closed_or_dissolved_count += 1
            continue

        if _is_normal_status(text):
            normal_count += 1

    return normal_count, closed_or_dissolved_count


def _extract_number_from_value(val: object) -> float:
    if val is None:
        return 0.0
    text = str(val).strip()
    if not text:
        return 0.0

    direct = re.sub(r"[,\sบาท]+", "", text)
    try:
        return float(direct)
    except ValueError:
        pass

    matches = re.findall(r"-?\d+(?:,\d{3})*(?:\.\d+)?", text)
    if not matches:
        return 0.0

    nums = [float(m.replace(",", "")) for m in matches]
    if len(nums) == 1:
        return nums[0]
    return sum(nums) / len(nums)


def sum_column(df: pd.DataFrame, col_name: str | None) -> float:
    if not col_name or col_name not in df.columns or df.empty:
        return 0.0
    return float(df[col_name].map(_extract_number_from_value).sum())


def build_province_summary(df: pd.DataFrame, code_col: str) -> pd.DataFrame:
    matched_cols = {
        label: find_matching_column(df, keywords)
        for label, keywords, _, _ in SUMMARY_SPECS
    }

    work_df = df.copy()
    work_df["_prefix"] = work_df[code_col].astype(str).str.strip().str[:2]

    records: list[dict[str, object]] = []
    known_prefixes = set(PROVINCE_PREFIX_MAP.keys())

    for prefix, prov_name in PROVINCE_PREFIX_MAP.items():
        sub = work_df[work_df["_prefix"] == prefix]
        row: dict[str, object] = {
            "หมวดรหัส": f"{prefix}xxx",
            "จังหวัด": prov_name,
            "จำนวนแถว": int(len(sub)),
        }
        total_sum = 0.0
        for label, _, _, _ in SUMMARY_SPECS:
            val = sum_column(sub, matched_cols[label])
            row[label] = round(val, 2)
            total_sum += val
        row["รวมทั้งหมด"] = round(total_sum, 2)
        records.append(row)

    other_sub = work_df[
        (work_df["_prefix"] != "") & (~work_df["_prefix"].isin(known_prefixes))
    ]
    if not other_sub.empty:
        other_row: dict[str, object] = {
            "หมวดรหัส": "อื่นๆ",
            "จังหวัด": "อื่นๆ",
            "จำนวนแถว": int(len(other_sub)),
        }
        total_sum = 0.0
        for label, _, _, _ in SUMMARY_SPECS:
            val = sum_column(other_sub, matched_cols[label])
            other_row[label] = round(val, 2)
            total_sum += val
        other_row["รวมทั้งหมด"] = round(total_sum, 2)
        records.append(other_row)

    return pd.DataFrame(records)


def build_office_summary_in_province(
    df: pd.DataFrame,
    code_col: str,
    lookup_df: pd.DataFrame,
    province_name: str,
) -> pd.DataFrame:
    matched_cols = {
        label: find_matching_column(df, keywords)
        for label, keywords, _, _ in SUMMARY_SPECS
    }
    code_name_map = build_code_name_map(lookup_df, df, code_col)
    name_col = find_office_name_column(df)

    work_df = df.copy()
    work_df["_code"] = work_df[code_col].astype(str).str.strip()

    base_codes = sorted(
        [
            c
            for c in work_df["_code"].unique()
            if c != "" and not (c.isdigit() and len(c) > 5)
        ]
    )
    if not base_codes:
        base_codes = sorted([c for c in work_df["_code"].unique() if c != ""])

    grouped_by_name: dict[str, dict[str, object]] = {}

    for code_val in base_codes:
        sub = work_df[work_df["_code"] == code_val]
        office_name = code_name_map.get(code_val, "").strip()
        if not office_name and name_col and not sub.empty:
            office_name = str(sub.iloc[0][name_col]).strip()
        display_name = office_name or code_val

        if display_name not in grouped_by_name:
            grouped_by_name[display_name] = {
                "รหัสที่ทำการ": code_val,
                "ที่ทำการ": display_name,
                "จังหวัด": province_name,
                "จำนวนแถว": 0,
                "รวมทั้งหมด": 0.0,
                **{label: 0.0 for label, _, _, _ in SUMMARY_SPECS},
            }

        entry = grouped_by_name[display_name]
        entry["จำนวนแถว"] = int(entry["จำนวนแถว"]) + int(len(sub))
        total_sum = float(entry["รวมทั้งหมด"])
        for label, _, _, _ in SUMMARY_SPECS:
            val = sum_column(sub, matched_cols[label])
            entry[label] = round(float(entry[label]) + val, 2)
            total_sum += val
        entry["รวมทั้งหมด"] = round(total_sum, 2)

    return pd.DataFrame(list(grouped_by_name.values()))


def _emit_html(html: str) -> None:
    if hasattr(st, "html"):
        st.html(html)
    else:
        st.markdown(html, unsafe_allow_html=True)


def inject_styles(compact_table: bool) -> None:
    table_css = (
        "[data-testid='stDataFrame'] th, [data-testid='stDataFrame'] td { font-size: 11.5px !important; padding: 2px 6px !important; white-space: nowrap !important; }"
        if compact_table
        else "[data-testid='stDataFrame'] th, [data-testid='stDataFrame'] td { font-size: 13px !important; padding: 5px 10px !important; }"
    )

    css_html = (
        '<link rel="preconnect" href="https://fonts.googleapis.com">'
        '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
        '<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+Thai:wght@400;500;600;700&family=Prompt:wght@400;500;600;700&display=swap" rel="stylesheet">'
        "<style>"
        "html, body, [class*='css'], .stMarkdown, .stTextInput, .stSelectbox, button { font-family: 'Prompt', 'Noto Sans Thai', sans-serif !important; }"
        "[data-testid='stSidebar'], [data-testid='collapsedControl'] { display: none !important; width: 0 !important; }"
        "header[data-testid='stHeader'] { background: transparent !important; border-bottom: 1px solid rgba(196, 138, 212, 0.25) !important; height: 2.85rem !important; }"
        ".block-container { padding-top: 3.35rem !important; padding-bottom: 1.0rem !important; padding-left: 1.25rem !important; padding-right: 1.25rem !important; max-width: 100% !important; width: 100% !important; }"
        ".admin-header-marker { display: none; }"
        "div[data-testid='stVerticalBlock']:has(> div [data-testid='stMarkdown'] .admin-header-marker) { position: relative; background: linear-gradient(115deg, #eef6ff 0%, #fbf7ff 52%, #fff0f4 100%); border: 2px solid #c48ad4 !important; border-radius: 14px; padding: 8px 14px; margin-top: 2px; margin-bottom: 10px; box-shadow: 0 2px 8px rgba(148, 163, 184, 0.14); width: 100% !important; }"
        ".admin-title { font-size: 1.12rem; font-weight: 700; color: #1e3a8a; margin: 0; line-height: 1.2; white-space: nowrap; }"
        ".admin-filter-inline { font-size: 0.76rem; font-weight: 600; color: #9f1239; text-align: right; white-space: nowrap; }"
        ".office-hero-box { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-height: 40px; padding: 6px 14px; border-radius: 13px; background: linear-gradient(115deg, #dceeff 0%, #f3e8ff 52%, #ffe3e9 100%); border: 2px solid #c48ad4 !important; box-shadow: 0 2px 8px rgba(148, 163, 184, 0.14); }"
        ".office-hero-prefix { font-size: 1.05rem; font-weight: 600; color: #0f172a; }"
        ".office-hero-sep { font-size: 1rem; font-weight: 500; color: #64748b; }"
        ".office-hero-name { font-size: 1.12rem; font-weight: 700; color: #1e3a8a; }"
        ".office-hero-code { display: inline-flex; align-items: center; padding: 2px 10px; border-radius: 999px; font-size: 0.92rem; font-weight: 700; color: #9f1239; background: rgba(255, 255, 255, 0.95); border: 1.5px solid #e58eb0; }"
        "div[data-testid='stButton'] > button[kind='secondary'] { border-radius: 11px !important; border: 1.8px solid #c48ee8 !important; background: linear-gradient(135deg, #efe2ff 0%, #ffdbe8 100%) !important; color: #5b21b6 !important; font-weight: 600 !important; min-height: 34px !important; padding: 0.25rem 0.7rem !important; font-size: 0.84rem !important; white-space: nowrap !important; }"
        ".logout-slot-marker { display: none; }"
        ".summary-grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 7px; margin-bottom: 10px; width: 100%; }"
        ".pastel-card { border-radius: 11px; padding: 8px 10px; border: 1.5px solid rgba(15, 23, 42, 0.09); margin-bottom: 0; width: 100%; min-width: 0; box-sizing: border-box; }"
        ".pastel-blue { background: linear-gradient(135deg, #e8f3ff 0%, #f5f9ff 100%); border-color: #b7d7fa; border-left: 4px solid #60a5fa; }"
        ".pastel-mint { background: linear-gradient(135deg, #e6f7ef 0%, #f4fbf8 100%); border-color: #aee3cb; border-left: 4px solid #34d399; }"
        ".pastel-peach { background: linear-gradient(135deg, #fff0e5 0%, #fff8f4 100%); border-color: #f3ccb0; border-left: 4px solid #fb923c; }"
        ".pastel-lavender { background: linear-gradient(135deg, #f1ebff 0%, #f8f6ff 100%); border-color: #d3c2fa; border-left: 4px solid #a78bfa; }"
        ".pastel-rose { background: linear-gradient(135deg, #ffe8ee 0%, #fff6f8 100%); border-color: #f4b8c8; border-left: 4px solid #fb7185; }"
        ".pastel-total { background: linear-gradient(135deg, #4338ca 0%, #7e22ce 55%, #be185d 100%); border: 2px solid #f59e0b; border-left: 5px solid #fbbf24; box-shadow: 0 4px 12px rgba(109, 40, 217, 0.24); }"
        ".pastel-total .pastel-label { color: #fef3c7; font-weight: 600; }"
        ".pastel-total .pastel-value { color: #ffffff; }"
        ".pastel-total .pastel-unit { color: #fde68a; }"
        ".pastel-label { font-size: 0.7rem; font-weight: 500; color: #334155; margin-bottom: 3px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }"
        ".pastel-value { font-size: 0.98rem; font-weight: 700; color: #0f172a; line-height: 1.2; display: flex; align-items: baseline; gap: 3px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }"
        ".pastel-unit { font-size: 0.7rem; font-weight: 600; color: #475569; }"
        ".dash-grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-bottom: 12px; width: 100%; }"
        ".bar-panel { background: #ffffff; border: 1.5px solid #e2e8f0; border-radius: 12px; overflow: hidden; width: 100%; min-width: 0; box-sizing: border-box; }"
        ".chart-header { padding: 8px 14px; font-size: 0.92rem; font-weight: 700; color: #0f172a; border-bottom: 1px solid rgba(15, 23, 42, 0.08); width: 100%; box-sizing: border-box; }"
        ".chart-header-blue { background: linear-gradient(90deg, #dceeff 0%, #eef6ff 100%); border-left: 4px solid #60a5fa; }"
        ".chart-header-mint { background: linear-gradient(90deg, #d7f5e8 0%, #ecfaf3 100%); border-left: 4px solid #34d399; }"
        ".chart-header-peach { background: linear-gradient(90deg, #ffe7d4 0%, #fff4eb 100%); border-left: 4px solid #fb923c; }"
        ".chart-header-lavender { background: linear-gradient(90deg, #eadfff 0%, #f5f0ff 100%); border-left: 4px solid #a78bfa; }"
        ".chart-header-rose { background: linear-gradient(90deg, #fde8e8 0%, #fef6dc 50%, #e4f7ec 100%); border-left: 4px solid #f28b82; }"
        ".bar-panel-body { padding: 10px 14px; }"
        ".bar-row { display: grid; grid-template-columns: 118px minmax(0, 1fr) 82px; align-items: center; gap: 8px; margin-bottom: 7px; font-size: 12px; }"
        ".bar-row:last-child { margin-bottom: 0; }"
        ".bar-label { color: #1e293b; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }"
        ".bar-track { background: #f1f5f9; border-radius: 6px; height: 20px; overflow: hidden; width: 100%; }"
        ".bar-fill { height: 100%; border-radius: 6px; transition: width 0.2s ease; }"
        ".bar-val { color: #0f172a; font-weight: 600; text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }"
        ".login-box-marker { display: none; }"
        "div[data-testid='stForm']:has(.login-box-marker) { position: relative; background: linear-gradient(135deg, #ffe9ec 0%, #e8f3ff 52%, #e6f8ef 100%) !important; border: 2px solid #93c5fd !important; border-radius: 20px !important; padding: 22px 24px 20px 24px !important; margin-top: 2.5rem !important; }"
        ".login-title { font-size: 1.48rem; font-weight: 700; margin: 2px 0 16px 0; text-align: center; color: #1d4ed8; }"
        "@media (max-width: 1360px) {"
        "  .summary-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }"
        "}"
        "@media (max-width: 1100px) {"
        "  .summary-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }"
        "}"
        "@media (min-width: 769px) {"
        "  div[data-testid='stVerticalBlock']:has(> div [data-testid='stMarkdown'] .admin-header-marker) [data-testid='stHorizontalBlock'] { display: flex !important; flex-wrap: nowrap !important; align-items: center !important; gap: 0.45rem !important; width: 100% !important; }"
        "  div[data-testid='stVerticalBlock']:has(> div [data-testid='stMarkdown'] .admin-header-marker) [data-testid='stColumn']:first-child { flex: 0 0 auto !important; width: auto !important; display: flex !important; align-items: center !important; gap: 10px !important; }"
        "  div[data-testid='stVerticalBlock']:has(> div [data-testid='stMarkdown'] .admin-header-marker) [data-testid='stColumn']:nth-child(2) { flex: 0 0 auto !important; width: auto !important; }"
        "  div[data-testid='stVerticalBlock']:has(> div [data-testid='stMarkdown'] .admin-header-marker) [data-testid='stColumn']:has(.logout-slot-marker) { flex: 0 0 auto !important; width: auto !important; margin-left: auto !important; display: flex !important; justify-content: flex-end !important; }"
        "  .admin-filter-box { flex: 0 0 auto !important; display: flex !important; align-items: center !important; gap: 8px !important; margin-left: 16px !important; }"
        "  .admin-filter-box [data-testid='stHorizontalBlock'] { gap: 0.35rem !important; }"
        "  .admin-filter-box [data-testid='stSelectbox'] { width: 210px !important; max-width: 210px !important; }"
        "  .admin-filter-box [data-testid='stPopover'] { width: auto !important; }"
        "  .prov-filter-box { flex: 0 0 auto !important; display: flex !important; align-items: center !important; gap: 8px !important; margin-left: 14px !important; }"
        "  .prov-filter-box [data-testid='stHorizontalBlock'] { gap: 0.35rem !important; }"
        "  .prov-filter-box [data-testid='stSelectbox'] { width: 190px !important; max-width: 190px !important; }"
        "}"
        "@media (max-width: 768px) {"
        "  .block-container { padding-top: 2.95rem !important; padding-left: 0.65rem !important; padding-right: 0.65rem !important; }"
        "  .summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }"
        "  .dash-grid-2 { grid-template-columns: minmax(0, 1fr); }"
        "  .bar-row { grid-template-columns: 92px minmax(0, 1fr) 72px; }"
        "  div[data-testid='stVerticalBlock']:has(> div [data-testid='stMarkdown'] .admin-header-marker) { padding-top: 12px !important; padding-right: 12px !important; }"
        "  .admin-title { font-size: 0.95rem !important; padding-right: 92px !important; white-space: normal !important; }"
        "  .office-hero-box { min-height: 34px; padding: 5px 10px; gap: 5px; }"
        "  .office-hero-prefix, .office-hero-name { font-size: 0.86rem; }"
        "  .office-hero-code { font-size: 0.76rem; padding: 1px 7px; }"
        "  div[data-testid='stVerticalBlock']:has(> div [data-testid='stMarkdown'] .admin-header-marker) [data-testid='stHorizontalBlock'] { flex-wrap: wrap !important; }"
        "  div[data-testid='stVerticalBlock']:has(> div [data-testid='stMarkdown'] .admin-header-marker) [data-testid='stColumn']:has(.logout-slot-marker) { position: absolute !important; top: 10px !important; right: 12px !important; width: auto !important; min-width: 0 !important; flex: 0 0 auto !important; z-index: 10; }"
        "  div[data-testid='stVerticalBlock']:has(> div [data-testid='stMarkdown'] .admin-header-marker) [data-testid='stColumn']:has(.logout-slot-marker) button { min-height: 28px !important; height: 28px !important; padding: 2px 9px !important; font-size: 0.74rem !important; border-radius: 8px !important; }"
        "  div[data-testid='stVerticalBlock']:has(> div [data-testid='stMarkdown'] .admin-header-marker) [data-testid='stColumn']:nth-child(2) { margin-top: 8px !important; }"
        "}"
        + table_css
        + "</style>"
    )
    _emit_html(css_html)


def _render_logout_button(key_name: str) -> None:
    st.markdown('<span class="logout-slot-marker"></span>', unsafe_allow_html=True)
    if st.button("ออกจากระบบ", key=key_name, type="secondary"):
        st.session_state.pop("auth", None)
        st.session_state["page"] = "table"
        st.rerun()


def render_summary_cards(df: pd.DataFrame) -> None:
    expense_df = filter_active_expense_rows(df)
    cards_html: list[str] = ['<div class="summary-grid">']
    total_expense = 0.0

    for label, keywords, theme, unit in SUMMARY_SPECS:
        matched_col = find_matching_column(expense_df, keywords)
        total = sum_column(expense_df, matched_col)
        total_expense += total
        formatted = f"{total:,.0f}" if total.is_integer() else f"{total:,.2f}"
        cards_html.append(
            f'<div class="pastel-card {theme}">'
            f'<div class="pastel-label" title="{escape(label)}">{escape(label)}</div>'
            f'<div class="pastel-value" title="{escape(formatted)} {escape(unit)}">{escape(formatted)}'
            f'<span class="pastel-unit">{escape(unit)}</span></div>'
            f"</div>"
        )

    normal_count, closed_or_dissolved_count = count_office_status(df)
    cards_html.append(
        '<div class="pastel-card pastel-mint">'
        '<div class="pastel-label" title="สถานะ ปกติ">สถานะ ปกติ</div>'
        f'<div class="pastel-value">{normal_count:,}<span class="pastel-unit">รายการ</span></div>'
        "</div>"
    )
    cards_html.append(
        '<div class="pastel-card pastel-rose">'
        '<div class="pastel-label" title="ปิดชั่วคราว / ยุบ">ปิดชั่วคราว / ยุบ</div>'
        f'<div class="pastel-value">{closed_or_dissolved_count:,}<span class="pastel-unit">รายการ</span></div>'
        "</div>"
    )

    total_formatted = (
        f"{total_expense:,.0f}"
        if float(total_expense).is_integer()
        else f"{total_expense:,.2f}"
    )
    cards_html.append(
        '<div class="pastel-card pastel-total">'
        '<div class="pastel-label" title="ค่าใช้จ่ายทั้งหมด (เฉพาะสถานะปกติ)">ค่าใช้จ่ายทั้งหมด</div>'
        f'<div class="pastel-value" title="{escape(total_formatted)} บาท">{escape(total_formatted)}'
        '<span class="pastel-unit">บาท</span></div>'
        "</div>"
    )
    cards_html.append("</div>")
    st.markdown("".join(cards_html), unsafe_allow_html=True)


def _build_bar_panel_html(
    summary_df: pd.DataFrame,
    label_col: str,
    metric_label: str,
    title: str,
    header_cls: str,
    bar_color: str,
    top_n: int | None = None,
) -> str:
    raw_series = (
        summary_df[metric_label]
        if metric_label in summary_df.columns
        else pd.Series(0.0, index=summary_df.index)
    )
    plot_df = pd.DataFrame(
        {
            "รายการ": summary_df[label_col].astype(str).str.strip(),
            "มูลค่า": raw_series.map(_extract_number_from_value).astype(float),
        }
    )
    plot_df = (
        plot_df.groupby("รายการ", as_index=False)["มูลค่า"]
        .sum()
        .sort_values("มูลค่า", ascending=False)
    )
    if top_n is not None and top_n > 0:
        plot_df = plot_df.head(top_n)

    if plot_df.empty:
        return (
            f'<div class="bar-panel">'
            f'<div class="chart-header {header_cls}">{escape(title)}</div>'
            f'<div class="bar-panel-body">ไม่มีข้อมูลสำหรับแสดงกราฟ</div>'
            f"</div>"
        )

    max_val = max(float(plot_df["มูลค่า"].max()), 1.0)
    rows_html: list[str] = []
    for _, r in plot_df.iterrows():
        lbl = str(r["รายการ"])
        val = float(r["มูลค่า"])
        pct = max(0.0, min(100.0, (val / max_val) * 100.0))
        val_str = f"{val:,.0f}" if val.is_integer() else f"{val:,.2f}"
        rows_html.append(
            f'<div class="bar-row">'
            f'<div class="bar-label" title="{escape(lbl)}">{escape(lbl)}</div>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{pct:.1f}%;background:{bar_color};"></div></div>'
            f'<div class="bar-val">{escape(val_str)}</div>'
            f"</div>"
        )

    return (
        f'<div class="bar-panel">'
        f'<div class="chart-header {header_cls}">{escape(title)}</div>'
        f'<div class="bar-panel-body">{"".join(rows_html)}</div>'
        f"</div>"
    )


def _render_horizontal_bar_chart(
    summary_df: pd.DataFrame,
    label_col: str,
    metric_label: str,
    bar_color: str,
    height: int = 275,
    bar_size: int = 20,
    gradient_by_rank: bool = False,
    top_n: int | None = None,
) -> None:
    raw_series = (
        summary_df[metric_label]
        if metric_label in summary_df.columns
        else pd.Series(0.0, index=summary_df.index)
    )
    plot_df = pd.DataFrame(
        {
            "รายการ": summary_df[label_col].astype(str).str.strip(),
            "มูลค่า": raw_series.map(_extract_number_from_value).astype(float),
        }
    )
    plot_df = (
        plot_df.groupby("รายการ", as_index=False)["มูลค่า"]
        .sum()
        .sort_values("มูลค่า", ascending=False)
    )
    if top_n is not None and top_n > 0:
        plot_df = plot_df.head(top_n)

    item_order = plot_df["รายการ"].tolist()
    if not item_order:
        st.info("ไม่มีข้อมูลสำหรับแสดงกราฟ")
        return

    if alt is not None:
        if gradient_by_rank:
            n_items = max(len(item_order), 1)
            palette = [
                RANK_GRADIENT_COLORS[
                    min(
                        int(
                            round(
                                i
                                * (len(RANK_GRADIENT_COLORS) - 1)
                                / max(n_items - 1, 1)
                            )
                        ),
                        len(RANK_GRADIENT_COLORS) - 1,
                    )
                ]
                for i in range(len(item_order))
            ]
            color_enc = alt.Color(
                "รายการ:N",
                scale=alt.Scale(domain=item_order, range=palette),
                legend=None,
            )
        else:
            color_enc = alt.value(bar_color)

        base = alt.Chart(plot_df).encode(
            y=alt.Y(
                "รายการ:N",
                sort=item_order,
                title=None,
                axis=alt.Axis(labelAngle=0, labelLimit=240, labelFontSize=12),
            ),
            x=alt.X(
                "มูลค่า:Q",
                title="บาท",
                axis=alt.Axis(format=",.0f", labelAngle=0, tickCount=5),
            ),
            tooltip=[
                alt.Tooltip("รายการ:N", title="ที่ทำการ / จังหวัด"),
                alt.Tooltip("มูลค่า:Q", title=metric_label, format=",.2f"),
            ],
        )
        bars = base.mark_bar(cornerRadiusEnd=4, height=bar_size).encode(color=color_enc)
        labels = base.mark_text(
            align="left",
            baseline="middle",
            dx=5,
            fontSize=11,
            color="#0f172a",
        ).encode(text=alt.Text("มูลค่า:Q", format=",.0f"))

        chart = (bars + labels).properties(height=height)
        try:
            st.altair_chart(chart, width="stretch")
        except TypeError:
            st.altair_chart(chart, use_container_width=True)
    else:
        ordered_plot = plot_df.set_index("รายการ").loc[item_order, ["มูลค่า"]]
        st.bar_chart(ordered_plot, horizontal=True, height=height)


def _format_number_cell(val: object) -> str:
    num = float(val)
    return f"{num:,.0f}" if num.is_integer() else f"{num:,.2f}"


def _style_summary_table(summary_df: pd.DataFrame, is_province_scope: bool):
    ordered_df = summary_df.sort_values("รวมทั้งหมด", ascending=False).reset_index(
        drop=True
    )
    palette_cycle = list(PROVINCE_PASTEL_COLORS.values())

    def _row_bg(row: pd.Series) -> list[str]:
        if is_province_scope:
            prov = str(row.get("จังหวัด", "")).strip()
            bg = PROVINCE_PASTEL_COLORS.get(prov, "#ffffff")
        else:
            bg = palette_cycle[row.name % len(palette_cycle)]
        style = f"background-color: {bg}; color: #0f172a;"
        return [style] * len(row)

    num_cols = ["จำนวนแถว"] + [spec[0] for spec in SUMMARY_SPECS] + ["รวมทั้งหมด"]
    format_map = {col: _format_number_cell for col in num_cols if col in ordered_df.columns}
    return ordered_df.style.apply(_row_bg, axis=1).format(format_map)


def render_dashboard_page(
    df: pd.DataFrame,
    code_col: str,
    lookup_df: pd.DataFrame,
    user: str,
    role: str,
    province_prefix: str = "",
    province_name: str = "",
) -> None:
    is_province_scope = role == "province" and bool(province_prefix)
    scoped_df = (
        filter_province_rows(df, code_col, province_prefix)
        if is_province_scope
        else df
    )
    active_scoped_df = filter_active_expense_rows(scoped_df)

    header_title = (
        f"แดชบอร์ดสรุปข้อมูล ปณอ. จังหวัด{province_name}"
        if is_province_scope
        else "แดชบอร์ดสรุปข้อมูล ปณอ. 8 จังหวัด"
    )

    with st.container():
        st.markdown('<span class="admin-header-marker"></span>', unsafe_allow_html=True)
        d_left, d_back, d_out = st.columns([2.6, 1.0, 1.15], vertical_alignment="center")
        with d_left:
            st.markdown(
                f'<div class="admin-title">{escape(header_title)}</div>',
                unsafe_allow_html=True,
            )
        with d_back:
            if st.button("กลับหน้าข้อมูล", key="dash_back_btn", type="secondary"):
                st.session_state["page"] = "table"
                st.rerun()
        with d_out:
            _render_logout_button("dash_logout_btn")

    render_summary_cards(scoped_df)

    if is_province_scope:
        summary_df = build_office_summary_in_province(
            active_scoped_df, code_col, lookup_df, province_name
        )
        label_col = "ที่ทำการ"
        rank_title = f"อันดับรวมทั้งหมดแต่ละที่ทำการในจังหวัด{province_name} (เฉพาะสถานะปกติ)"
        top_n_for_cards: int | None = 7
    else:
        summary_df = build_province_summary(active_scoped_df, code_col)
        label_col = "จังหวัด"
        rank_title = "อันดับรวมทั้งหมดแต่ละจังหวัด (เฉพาะสถานะปกติ)"
        top_n_for_cards = None

    if summary_df.empty:
        st.info("ไม่พบข้อมูลสำหรับสรุปในแดชบอร์ด")
        return

    chart_styles = {
        "pastel-blue": ("#60a5fa", "chart-header-blue"),
        "pastel-mint": ("#34d399", "chart-header-mint"),
        "pastel-peach": ("#fb923c", "chart-header-peach"),
        "pastel-lavender": ("#a78bfa", "chart-header-lavender"),
    }

    panels_html: list[str] = ['<div class="dash-grid-2">']
    for label, _, theme, _ in SUMMARY_SPECS:
        bar_color, header_cls = chart_styles.get(theme, ("#60a5fa", "chart-header-blue"))
        card_header = f"{label} 7 อันดับแรก บาท" if is_province_scope else f"{label} บาท"
        panels_html.append(
            _build_bar_panel_html(
                summary_df,
                label_col,
                label,
                card_header,
                header_cls,
                bar_color,
                top_n=top_n_for_cards,
            )
        )
    panels_html.append("</div>")
    st.markdown("".join(panels_html), unsafe_allow_html=True)

    dynamic_height = max(310, min(680, len(summary_df) * 28 + 90)) if is_province_scope else 310
    st.markdown(
        f'<div class="chart-header chart-header-rose" style="border-radius:11px 11px 0 0;">{escape(rank_title)}</div>',
        unsafe_allow_html=True,
    )
    _render_horizontal_bar_chart(
        summary_df,
        label_col,
        "รวมทั้งหมด",
        "#f28b82",
        height=dynamic_height,
        bar_size=22,
        gradient_by_rank=True,
    )

    styled_table = _style_summary_table(summary_df, is_province_scope=not is_province_scope)
    try:
        st.dataframe(styled_table, width="stretch", hide_index=True, height=360)
    except TypeError:
        st.dataframe(styled_table, use_container_width=True, hide_index=True, height=360)

    if is_province_scope:
        st.caption(f"ผู้ใช้งาน: {user} | สังกัดจังหวัด{province_name} | อ้างอิงคอลัมน์ {code_col} | ยอดรวมนับเฉพาะสถานะปกติ")
    else:
        st.caption(
            f"ผู้ใช้งาน: {user} | แบ่งกลุ่มจังหวัดตามเลข 2 ตัวหน้าของ {code_col} "
            "38=บึงกาฬ 39=หนองบัวลำภู 40=ขอนแก่น 41=อุดรธานี 42=เลย 43=หนองคาย 44=มหาสารคาม 46=กาฬสินธุ์ | ยอดรวมนับเฉพาะสถานะปกติ"
        )


def login_screen(use_service_account: bool, cache_bust: int) -> None:
    inject_styles(compact_table=True)
    _, center, _ = st.columns([1.2, 1, 1.2])
    with center:
        with st.form("login_form"):
            st.markdown('<span class="login-box-marker"></span>', unsafe_allow_html=True)
            st.markdown('<div class="login-title">เข้าสู่ระบบ</div>', unsafe_allow_html=True)
            username = st.text_input("Username").strip()
            password = st.text_input("Password", type="password").strip()
            try:
                submitted = st.form_submit_button("เข้าสู่ระบบ", width="stretch")
            except TypeError:
                submitted = st.form_submit_button("เข้าสู่ระบบ", use_container_width=True)

    if not submitted:
        return

    admin_user = get_admin_username()
    if not username or not password:
        st.error("กรุณากรอก Username และ Password")
        return

    if username.lower() == admin_user.lower():
        if password == ADMIN_PASSWORD:
            st.session_state["auth"] = {
                "role": "admin",
                "user": admin_user,
                "office_name": "",
                "province_prefix": "",
                "province_name": "",
            }
            st.session_state["page"] = "table"
            st.rerun()
        else:
            st.error("รหัสผ่าน Admin ไม่ถูกต้อง")
            return

    if password != OFFICE_PASSWORD:
        st.error("Password ไม่ถูกต้อง")
        return

    lookup_df, lookup_err = load_lookup_dataframe(use_service_account, OFFICE_LOOKUP_SHEET, cache_bust)
    if lookup_err or lookup_df.empty:
        st.error(
            f'ไม่สามารถตรวจสอบรหัสจากชีต "{OFFICE_LOOKUP_SHEET}" ได้'
            + (f": {lookup_err}" if lookup_err else "")
        )
        return

    is_prov, matched_prov_code, prov_prefix, prov_name = match_province_login(username, lookup_df)
    if is_prov:
        st.session_state["auth"] = {
            "role": "province",
            "user": matched_prov_code,
            "office_name": prov_name,
            "province_prefix": prov_prefix,
            "province_name": prov_name,
        }
        st.session_state["page"] = "table"
        st.rerun()

    found, matched_code, office_name = match_office_in_lookup(lookup_df, username)
    if not found:
        st.error(f'ไม่พบรหัสที่ทำการหรือจังหวัด "{username}" ในชีต "{OFFICE_LOOKUP_SHEET}"')
        return

    st.session_state["auth"] = {
        "role": "office",
        "user": matched_code,
        "office_name": office_name,
        "province_prefix": matched_code[:2],
        "province_name": PROVINCE_PREFIX_MAP.get(matched_code[:2], ""),
    }
    st.session_state["page"] = "table"
    st.rerun()


def main() -> None:
    st.session_state.setdefault("cache_bust", 0)
    st.session_state.setdefault("compact_table", True)
    st.session_state.setdefault("gid", DEFAULT_GID)
    st.session_state.setdefault("lookup_sheet_name", OFFICE_LOOKUP_SHEET)
    st.session_state.setdefault("worksheet_name", "")
    st.session_state.setdefault("page", "table")

    use_service_account = "gcp_service_account" in st.secrets

    if "auth" not in st.session_state:
        login_screen(use_service_account, st.session_state["cache_bust"])
        return

    auth = st.session_state["auth"]
    role = auth["role"]
    user = auth["user"]
    province_prefix = str(auth.get("province_prefix", "")).strip()
    province_name = str(auth.get("province_name", "")).strip()

    inject_styles(compact_table=st.session_state["compact_table"])

    gid = st.session_state["gid"]
    lookup_sheet_name = st.session_state["lookup_sheet_name"]
    worksheet_name = st.session_state["worksheet_name"]

    try:
        if use_service_account:
            df = load_sheet_via_service_account(SHEET_ID, worksheet_name, st.session_state["cache_bust"])
        else:
            df = load_sheet_via_csv(SHEET_ID, gid, st.session_state["cache_bust"])
        lookup_df, _ = load_lookup_dataframe(use_service_account, lookup_sheet_name, st.session_state["cache_bust"])
    except Exception as exc:
        st.error(f"ไม่สามารถดึงข้อมูลจาก Google Sheets ได้: {exc}")
        return

    if df.empty:
        st.warning("ไม่พบข้อมูลใน Google Sheets")
        return

    code_col = find_code_column(df)
    if code_col is None:
        st.error("ไม่พบคอลัมน์รหัสในชีต รองรับ รหัส ปณ. รหัสไปรษณีย์ รหัสที่ทำการ รหัส")
        if role == "admin":
            st.caption(f"คอลัมน์ที่พบ: {list(df.columns)}")
            st.dataframe(df.head(5), hide_index=True)
        return

    df[code_col] = df[code_col].astype(str).str.strip()

    if role in ("admin", "province") and st.session_state["page"] == "dashboard":
        render_dashboard_page(
            df,
            code_col,
            lookup_df,
            user,
            role=role,
            province_prefix=province_prefix,
            province_name=province_name,
        )
        return

    if role == "admin":
        code_name_map = build_code_name_map(lookup_df, df, code_col)
        codes = ["ทั้งหมด"] + sorted([c for c in df[code_col].unique() if c != ""])

        def format_code_option(code_val: str) -> str:
            if code_val == "ทั้งหมด":
                return "ทั้งหมด"
            office_name = code_name_map.get(code_val, "").strip()
            return f"{code_val} {office_name}" if office_name else code_val

        with st.container():
            st.markdown('<span class="admin-header-marker"></span>', unsafe_allow_html=True)
            left_col, dash_col, mid_col, out_col = st.columns(
                [1.1, 0.8, 3.2, 1.0], vertical_alignment="center"
            )
            with left_col:
                st.markdown('<div class="admin-title">ข้อมูล ปณอ. แต่ละที่ทำการ</div>', unsafe_allow_html=True)
            with dash_col:
                if st.button("แดชบอร์ด", key="admin_dash_btn", type="secondary"):
                    st.session_state["page"] = "dashboard"
                    st.rerun()
            with mid_col:
                st.markdown('<div class="admin-filter-box">', unsafe_allow_html=True)
                lbl_c, sel_c, cfg_c = st.columns([0.55, 1.45, 0.65], vertical_alignment="center")
                with lbl_c:
                    st.markdown(f'<div class="admin-filter-inline">กรอง {escape(code_col)}</div>', unsafe_allow_html=True)
                with sel_c:
                    selected_code = st.selectbox(
                        f"กรองตาม {code_col}",
                        codes,
                        format_func=format_code_option,
                        label_visibility="collapsed",
                    )
                with cfg_c:
                    with st.popover("ตั้งค่า"):
                        st.markdown(f"**ผู้ใช้งาน:** `{user}`")
                        st.session_state["compact_table"] = st.toggle(
                            "บีบตารางแนวนอนสุด",
                            value=st.session_state["compact_table"],
                            key="cfg_compact_table",
                        )
                        new_gid = st.text_input("GID ของชีตหลัก", value=gid, key="cfg_gid").strip() or DEFAULT_GID
                        new_lookup = (
                            st.text_input("ชื่อชีตรายชื่อที่ทำการ", value=lookup_sheet_name, key="cfg_lookup").strip()
                            or OFFICE_LOOKUP_SHEET
                        )
                        new_ws = (
                            st.text_input("ชื่อแท็บหลัก Service Account", value=worksheet_name, key="cfg_ws").strip()
                            if use_service_account
                            else ""
                        )
                        if st.button("อัปเดตข้อมูลจาก Google Sheets", key="refresh_sheets_btn", type="primary"):
                            st.session_state["gid"] = new_gid
                            st.session_state["lookup_sheet_name"] = new_lookup
                            st.session_state["worksheet_name"] = new_ws
                            st.session_state["cache_bust"] += 1
                            load_sheet_via_csv.clear()
                            load_lookup_via_csv.clear()
                            if use_service_account:
                                load_sheet_via_service_account.clear()
                            st.toast("อัปเดตข้อมูลจาก Google Sheets แล้ว")
                            st.rerun()
                st.markdown("</div>", unsafe_allow_html=True)
            with out_col:
                _render_logout_button("admin_logout_btn")

        view_df = df if selected_code == "ทั้งหมด" else df[df[code_col] == selected_code]
    elif role == "province":
        prov_df = filter_province_rows(df, code_col, province_prefix)
        code_name_map = build_code_name_map(lookup_df, prov_df, code_col)
        codes = ["ทั้งหมด"] + sorted([c for c in prov_df[code_col].unique() if c != ""])

        def format_prov_code_option(code_val: str) -> str:
            if code_val == "ทั้งหมด":
                return "ทั้งหมด"
            office_name = code_name_map.get(code_val, "").strip()
            return f"{code_val} {office_name}" if office_name else code_val

        with st.container():
            st.markdown('<span class="admin-header-marker"></span>', unsafe_allow_html=True)
            left_col, dash_col, mid_col, out_col = st.columns(
                [1.3, 0.8, 2.3, 1.0], vertical_alignment="center"
            )
            with left_col:
                st.markdown(f'<div class="admin-title">ข้อมูล ปณอ. จังหวัด{escape(province_name)}</div>', unsafe_allow_html=True)
            with dash_col:
                if st.button("แดชบอร์ด", key="prov_dash_btn", type="secondary"):
                    st.session_state["page"] = "dashboard"
                    st.rerun()
            with mid_col:
                st.markdown('<div class="prov-filter-box">', unsafe_allow_html=True)
                lbl_c, sel_c = st.columns([0.62, 1.45], vertical_alignment="center")
                with lbl_c:
                    st.markdown(f'<div class="admin-filter-inline">กรอง {escape(code_col)}</div>', unsafe_allow_html=True)
                with sel_c:
                    selected_code = st.selectbox(
                        f"กรองตาม {code_col}",
                        codes,
                        format_func=format_prov_code_option,
                        label_visibility="collapsed",
                    )
                st.markdown("</div>", unsafe_allow_html=True)
            with out_col:
                _render_logout_button("prov_logout_btn")

        view_df = prov_df if selected_code == "ทั้งหมด" else prov_df[prov_df[code_col] == selected_code]
    else:
        found, matched_code, _ = match_office_in_lookup(lookup_df, user)
        if not lookup_df.empty and not found:
            st.error(f'ไม่พบรหัสที่ทำการ `{user}` ในชีต `{lookup_sheet_name}` แล้ว กรุณาติดต่อผู้ดูแลระบบ')
            return

        active_code = matched_code if found else user
        view_df = filter_office_rows(df, code_col, active_code)
        office_name = get_office_name_from_lookup(lookup_df, active_code, view_df) or str(auth.get("office_name", "")).strip()
        name_html = (
            f'<span class="office-hero-sep">·</span><span class="office-hero-name">{escape(office_name)}</span>'
            if office_name
            else ""
        )
        code_html = f'<span class="office-hero-code">{escape(active_code)}</span>'

        _, office_wrap, _ = st.columns([0.45, 7.1, 0.45])
        with office_wrap:
            head_left, head_right = st.columns([6.2, 1.05], vertical_alignment="center")
            with head_left:
                st.markdown(
                    f'<div class="office-hero-box"><span class="office-hero-prefix">ข้อมูล ปณอ.</span>{name_html}{code_html}</div>',
                    unsafe_allow_html=True,
                )
            with head_right:
                _render_logout_button("office_logout_btn")

            if view_df.empty:
                st.warning(f"ไม่พบข้อมูลของที่ทำการ `{active_code}` ในคอลัมน์ `{code_col}`")
                return

            render_summary_cards(view_df)

            display_df = format_display_dataframe(view_df)
            col_config = {
                col: st.column_config.TextColumn(col, width="small" if st.session_state["compact_table"] else "medium")
                for col in display_df.columns
            }
            compact_height = min(580, max(190, (len(display_df) + 1) * 38 + 24))
            try:
                st.dataframe(
                    display_df,
                    width="stretch",
                    hide_index=True,
                    column_config=col_config,
                    height=compact_height,
                )
            except TypeError:
                st.dataframe(
                    display_df,
                    use_container_width=True,
                    hide_index=True,
                    column_config=col_config,
                    height=compact_height,
                )
        return

    render_summary_cards(view_df)

    display_df = format_display_dataframe(view_df)
    col_config = {
        col: st.column_config.TextColumn(col, width="small" if st.session_state["compact_table"] else "medium")
        for col in display_df.columns
    }
    try:
        st.dataframe(
            display_df,
            width="stretch",
            hide_index=True,
            column_config=col_config,
            height=580,
        )
    except TypeError:
        st.dataframe(
            display_df,
            use_container_width=True,
            hide_index=True,
            column_config=col_config,
            height=580,
        )

    if role == "admin":
        st.caption(f"ลิงก์ต้นฉบับ: https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?gid={gid}#gid={gid}")


if __name__ == "__main__":
    main()
