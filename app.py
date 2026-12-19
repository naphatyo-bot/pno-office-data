from io import StringIO
import pandas as pd
import requests
import streamlit as st

SHEET_ID = "17PlF8hjbYEzNpj41cxEUNcavmdK0hts_LsgrG4K9A2M"
DEFAULT_GID = "0"
OFFICE_PASSWORD = "1234"

st.set_page_config(page_title="ข้อมูล ปณอ. แต่ละที่ทำการ", layout="wide")


def get_admin_credentials() -> tuple[str, str]:
    auth_cfg = st.secrets.get("auth", {})
    admin_user = str(
        auth_cfg.get("admin_username")
        or st.secrets.get("admin_username")
        or "admin"
    ).strip()
    admin_pass = str(
        auth_cfg.get("admin_password")
        or st.secrets.get("admin_password")
        or "admin1234"
    ).strip()
    return admin_user, admin_pass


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

    # รองรับกรณีกรอกรหัสไปรษณีย์ 5 หลัก เช่น 40000 แล้วในชีตเป็นรหัสย่อยที่ขึ้นต้นด้วยรหัสนั้น
    if target.isdigit() and len(target) == 5:
        return df[series.str.startswith(target)]

    return df.iloc[0:0]


def login_screen() -> None:
    st.markdown(
        """
        <style>
            .login-wrap {
                max-width: 400px;
                margin: 48px auto 0 auto;
                padding: 24px 28px;
                border: 1px solid rgba(49, 51, 63, 0.16);
                border-radius: 14px;
                background: rgba(255, 255, 255, 0.85);
            }
            .login-title {
                font-size: 1.45rem;
                font-weight: 700;
                margin-bottom: 4px;
                text-align: center;
            }
            .login-sub {
                font-size: 0.86rem;
                color: #5f6672;
                text-align: center;
                margin-bottom: 18px;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )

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

    admin_user, admin_pass = get_admin_credentials()

    if not username or not password:
        st.error("กรุณากรอก Username และ Password")
        return

    if username.lower() == admin_user.lower():
        if password == admin_pass:
            st.session_state["auth"] = {"role": "admin", "user": admin_user}
            st.rerun()
        else:
            st.error("รหัสผ่าน Admin ไม่ถูกต้อง")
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
        st.markdown(f"**สิทธิ์:** `{'Admin (ดูได้ทั้งหมด)' if role == 'admin' else 'ที่ทำการ (เฉพาะของตนเอง)'}`")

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
            st.dataframe(df.head(5), use_container_width=True)
        return

    df[code_col] = df[code_col].astype(str).str.strip()

    if role == "admin":
        codes = ["ทั้งหมด"] + sorted([c for c in df[code_col].unique() if c != ""])
        selected_code = st.selectbox(f"กรองตาม {code_col} (เฉพาะ Admin)", codes)
        view_df = df if selected_code == "ทั้งหมด" else df[df[code_col] == selected_code]
        viewed_label = selected_code
    else:
        view_df = filter_office_rows(df, code_col, user)
        viewed_label = user
        if view_df.empty:
            st.warning(f"ไม่พบข้อมูลของที่ทำการ `{user}` ในคอลัมน์ `{code_col}`")
            return

    col1, col2, col3 = st.columns(3)
    col1.metric("จำนวนแถวที่แสดง", len(view_df))
    col2.metric("จำนวนคอลัมน์", len(view_df.columns))
    col3.metric(f"{code_col} ที่ดู", viewed_label)

    st.dataframe(view_df, use_container_width=True)

    if role == "admin":
        st.caption(
            f"ลิงก์ต้นฉบับ: https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?gid={gid}#gid={gid}"
        )


if __name__ == "__main__":
    main()
