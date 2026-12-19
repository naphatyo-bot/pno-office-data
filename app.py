from io import StringIO
import re
import pandas as pd
import requests
import streamlit as st

SHEET_ID = "17PlF8hjbYEzNpj41cxEUNcavmdK0hts_LsgrG4K9A2M"
DEFAULT_GID = "0"
ADMIN_PASSWORD = "1234"
OFFICE_PASSWORD = "1234"

st.set_page_config(page_title="ข้อมูล ปณอ. แต่ละที่ทำการ", layout="wide")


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


def find_code_column(df: pd.DataFrame) -> str | None:
    priority_candidates = [
        "รหัสไปรษณีย์",
        "รหัส ปณ.",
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
    return None


def filter_office_rows(df: pd.DataFrame, code_col: str, user_code: str) -> pd.DataFrame:
    target = str(user_code).strip()
    series = df[code_col].astype(str).str.strip()

    exact = df[series == target]
    if not exact.empty:
        return exact

    if target.isdigit() and len(target) == 5:
        return df[series.str.startswith(target)]

    return df.iloc[0:0]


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


def inject_styles(compact_table: bool) -> None:
    table_css = (
        """
        [data-testid="stDataFrame"] th,
        [data-testid="stDataFrame"] td {
            font-size: 11.5px !important;
            padding: 3px 6px !important;
            white-space: nowrap !important;
        }
        """
        if compact_table
        else """
        [data-testid="stDataFrame"] th,
        [data-testid="stDataFrame"] td {
            font-size: 13px !important;
            padding: 6px 10px !important;
        }
        """
    )

    st.markdown(
        f"""
        <style>
            .block-container {{
                padding-top: 1.15rem !important;
                padding-bottom: 1.25rem !important;
                padding-left: 1.25rem !important;
                padding-right: 1.25rem !important;
                max-width: 100% !important;
            }}
            .pastel-grid {{
                display: grid;
                grid-template-columns: repeat(4, minmax(0, 1fr));
                gap: 12px;
                margin: 8px 0 14px 0;
            }}
            @media (max-width: 900px) {{
                .pastel-grid {{
                    grid-template-columns: repeat(2, minmax(0, 1fr));
                }}
            }}
            .pastel-card {{
                border-radius: 14px;
                padding: 14px 16px;
                border: 1px solid rgba(15, 23, 42, 0.06);
                box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
            }}
            .pastel-blue {{
                background: linear-gradient(135deg, #e8f3ff 0%, #f4f9ff 100%);
                border-left: 5px solid #7ab8f5;
            }}
            .pastel-mint {{
                background: linear-gradient(135deg, #e6f7ef 0%, #f3fbf7 100%);
                border-left: 5px solid #6ec8a2;
            }}
            .pastel-peach {{
                background: linear-gradient(135deg, #fff0e5 0%, #fff8f3 100%);
                border-left: 5px solid #f2a972;
            }}
            .pastel-lavender {{
                background: linear-gradient(135deg, #f1ebff 0%, #f8f5ff 100%);
                border-left: 5px solid #a98ef0;
            }}
            .pastel-label {{
                font-size: 0.84rem;
                font-weight: 600;
                color: #334155;
                margin-bottom: 4px;
            }}
            .pastel-value {{
                font-size: 1.45rem;
                font-weight: 700;
                color: #0f172a;
                line-height: 1.2;
            }}
            .pastel-sub {{
                font-size: 0.74rem;
                color: #64748b;
                margin-top: 4px;
            }}
            .login-wrap {{
                max-width: 400px;
                margin: 48px auto 0 auto;
                padding: 24px 28px;
                border: 1px solid rgba(49, 51, 63, 0.16);
                border-radius: 14px;
                background: rgba(255, 255, 255, 0.9);
            }}
            .login-title {{
                font-size: 1.45rem;
                font-weight: 700;
                margin-bottom: 4px;
                text-align: center;
            }}
            .login-sub {{
                font-size: 0.86rem;
                color: #5f6672;
                text-align: center;
                margin-bottom: 18px;
            }}
            {table_css}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_summary_cards(df: pd.DataFrame) -> None:
    specs = [
        (
            "ค่าบำเหน็จ",
            ["ค่าบำเหน็จ", "บำเหน็จ"],
            "pastel-blue",
        ),
        (
            "ค่าตอบแทนพิเศษ",
            ["ค่าตอบแทนพิเศษ", "ตอบแทนพิเศษ"],
            "pastel-mint",
        ),
        (
            "ค่าขนส่งถุง(รถยนต์)",
            ["ค่าขนส่งถุง(รถยนต์)", "ค่าขนส่งถุง (รถยนต์)", "ขนส่งถุงรถยนต์"],
            "pastel-peach",
        ),
        (
            "ค่า ผช.ต่อเดือน(ประมาณ)",
            [
                "ค่า ผช.ต่อเดือน(ประมาณ)",
                "ค่า ผช.ต่อเดือน (ประมาณ)",
                "ผช.ต่อเดือน",
                "ค่า ผช.นำจ่าย",
                "ผช.นำจ่าย",
            ],
            "pastel-lavender",
        ),
    ]

    cards_html = ['<div class="pastel-grid">']
    for label, keywords, theme in specs:
        matched_col = find_matching_column(df, keywords)
        total = sum_column(df, matched_col)
        formatted = f"{total:,.0f}" if total.is_integer() else f"{total:,.2f}"
        sub = f"คอลัมน์: {matched_col}" if matched_col else "ไม่พบคอลัมน์ในชีต"
        cards_html.append(
            f"""
            <div class="pastel-card {theme}">
                <div class="pastel-label">{label}</div>
                <div class="pastel-value">{formatted}</div>
                <div class="pastel-sub">{sub}</div>
            </div>
            """
        )
    cards_html.append("</div>")
    st.markdown("".join(cards_html), unsafe_allow_html=True)


def login_screen() -> None:
    inject_styles(compact_table=True)
    _, center, _ = st.columns([1, 1.2, 1])
    with center:
        st.markdown('<div class="login-wrap">', unsafe_allow_html=True)
        st.markdown('<div class="login-title">เข้าสู่ระบบ</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="login-sub">ข้อมูล ปณอ. แต่ละที่ทำการ</div>',
            unsafe_allow_html=True,
        )

        with st.form("login_form"):
            username = st.text_input("Username", placeholder="รหัสไปรษณีย์ หรือ Admin").strip()
            password = st.text_input("Password", type="password", placeholder="••••••••").strip()
            submitted = st.form_submit_button("เข้าสู่ระบบ", use_container_width=True)

        st.markdown("</div>", unsafe_allow_html=True)

    if not submitted:
        return

    admin_user = get_admin_username()

    if not username or not password:
        st.error("กรุณากรอก Username และ Password")
        return

    if username.lower() == admin_user.lower():
        if password == ADMIN_PASSWORD:
            st.session_state["auth"] = {"role": "admin", "user": admin_user}
            st.rerun()
        else:
            st.error("รหัสผ่าน Admin ไม่ถูกต้อง (ต้องใช้ 1234)")
            return

    if password == OFFICE_PASSWORD:
        st.session_state["auth"] = {"role": "office", "user": username}
        st.rerun()
    else:
        st.error("Username หรือ Password ไม่ถูกต้อง")


def main() -> None:
    if "cache_bust" not in st.session_state:
        st.session_state["cache_bust"] = 0

    if "auth" not in st.session_state:
        login_screen()
        return

    auth = st.session_state["auth"]
    role = auth["role"]
    user = auth["user"]
    use_service_account = "gcp_service_account" in st.secrets

    with st.sidebar:
        st.markdown(f"**ผู้ใช้งาน:** `{user}`")
        st.markdown(
            f"**สิทธิ์:** `{'Admin (ดูได้ทั้งหมด)' if role == 'admin' else 'ที่ทำการ (เฉพาะของตนเอง)'}`"
        )
        compact_table = st.toggle("บีบตารางแนวนอนสุด", value=True)

        gid = DEFAULT_GID
        worksheet_name = ""

        if role == "admin":
            st.divider()
            st.subheader("จัดการข้อมูล (Admin)")
            gid = (
                st.text_input("GID ของชีต", value=DEFAULT_GID).strip()
                or DEFAULT_GID
            )
            if use_service_account:
                worksheet_name = st.text_input(
                    "ชื่อแท็บ (ถ้าใช้ Service Account)", value=""
                ).strip()

            if st.button("อัปเดตข้อมูลจาก Google Sheets ตอนนี้", type="primary"):
                st.session_state["cache_bust"] += 1
                load_sheet_via_csv.clear()
                if use_service_account:
                    load_sheet_via_service_account.clear()
                st.rerun()

        st.divider()
        if st.button("ออกจากระบบ"):
            st.session_state.pop("auth", None)
            st.rerun()

    inject_styles(compact_table=compact_table)
    st.title("ข้อมูล ปณอ. แต่ละที่ทำการ")

    try:
        if use_service_account:
            df = load_sheet_via_service_account(
                SHEET_ID, worksheet_name, st.session_state["cache_bust"]
            )
        else:
            df = load_sheet_via_csv(
                SHEET_ID, gid, st.session_state["cache_bust"]
            )
    except Exception as exc:
        st.error(f"ไม่สามารถดึงข้อมูลจาก Google Sheets ได้: {exc}")
        return

    if df.empty:
        st.warning("ไม่พบข้อมูลใน Google Sheets")
        return

    code_col = find_code_column(df)
    if code_col is None:
        st.error(
            "ไม่พบคอลัมน์รหัสในชีต (รองรับ: รหัสไปรษณีย์, รหัส ปณ., รหัสที่ทำการ, รหัส)"
        )
        if role == "admin":
            st.caption(f"คอลัมน์ที่พบ: {list(df.columns)}")
            st.dataframe(df.head(5), use_container_width=True, hide_index=True)
        return

    df[code_col] = df[code_col].astype(str).str.strip()

    if role == "admin":
        top_left, top_right = st.columns([2, 3])
        with top_left:
            codes = ["ทั้งหมด"] + sorted([c for c in df[code_col].unique() if c != ""])
            selected_code = st.selectbox(f"กรองตาม {code_col} (เฉพาะ Admin)", codes)
        view_df = df if selected_code == "ทั้งหมด" else df[df[code_col] == selected_code]
        viewed_label = selected_code
        with top_right:
            m1, m2, m3 = st.columns(3)
            m1.metric("จำนวนแถว", len(view_df))
            m2.metric("จำนวนคอลัมน์", len(view_df.columns))
            m3.metric(f"{code_col}", viewed_label)
    else:
        view_df = filter_office_rows(df, code_col, user)
        viewed_label = user
        if view_df.empty:
            st.warning(f"ไม่พบข้อมูลของที่ทำการ `{user}` ในคอลัมน์ `{code_col}`")
            return
        m1, m2, m3 = st.columns(3)
        m1.metric("จำนวนแถว", len(view_df))
        m2.metric("จำนวนคอลัมน์", len(view_df.columns))
        m3.metric(f"{code_col}", viewed_label)

    render_summary_cards(view_df)

    col_config = {
        col: st.column_config.TextColumn(col, width="small" if compact_table else "medium")
        for col in view_df.columns
    }
    st.dataframe(
        view_df,
        use_container_width=True,
        hide_index=True,
        column_config=col_config,
        height=440,
    )

    if role == "admin":
        st.caption(
            f"ลิงก์ต้นฉบับ: https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?gid={gid}#gid={gid}"
        )


if __name__ == "__main__":
    main()
