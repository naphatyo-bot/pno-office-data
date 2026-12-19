from io import StringIO
import pandas as pd
import requests
import streamlit as st

SHEET_ID = "17PlF8hjbYEzNpj41cxEUNcavmdK0hts_LsgrG4K9A2M"
DEFAULT_GID = "0"
OFFICE_PASSWORDS = "1234"

st.set_page_config(page_title="ข้อมูล ปณอ. แต่ละที่ทำการ", layout="wide")


def get_admin_credentials() -> tuple[str, str]:
    auth_cfg = st.secrets.get("auth", {})
    admin_user = str(auth_cfg.get("admin_username", "admin")).strip()
    admin_pass = str(auth_cfg.get("admin_password", "admin1234")).strip()
    return admin_user, admin_pass


def normalize_table(raw_df: pd.DataFrame) -> pd.DataFrame:
    if raw_df.empty:
        return raw_df

    df = raw_df.copy()
    unnamed_ratio = sum(str(c).startswith("Unnamed:") for c in df.columns) / max(len(df.columns), 1)

    if unnamed_ratio >= 0.5:
        header = [str(x).strip() for x in df.iloc[0].tolist()]
        df = df.iloc[1:].reset_index(drop=True)
        seen: dict[str, int] = {}
        clean_cols: list[str] = []
        for idx, name in enumerate(header):
            base = name if name else f"คอลัมน์_{idx + 1}"
            count = seen.get(base, 0) + 1
            seen[base] = count
            clean_cols.append(base if count == 1 else f"{base}_{count}")
        df.columns = clean_cols

    df.columns = [str(c).strip() for c in df.columns]
    df = df.dropna(how="all").reset_index(drop=True)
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

    raw_df = pd.read_csv(StringIO(resp.text), dtype=str).fillna("")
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

    header = [str(c).strip() for c in values[0]]
    rows = values[1:]
    raw_df = pd.DataFrame(rows, columns=header).fillna("")
    return normalize_table(raw_df)


def find_code_column(df: pd.DataFrame) -> str | None:
    candidates = [
        "รหัส",
        "รหัสไปรษณีย์",
        "รหัส ปณ.",
        "รหัสที่ทำการ",
        "code",
        "postcode",
        "postal_code",
        "zip",
    ]
    lower_map = {c.lower() for c in candidates}
    for col in df.columns:
        if col.strip().lower() in lower_map:
            return col
    return None


def login_screen() -> None:
    st.title("เข้าสู่ระบบ — ข้อมูล ปณอ. แต่ละที่ทำการ")
    st.caption(
        "Admin ใช้บัญชีผู้ดูแล | ที่ทำการใช้ Username เป็นรหัสไปรษณีย์หรือรหัสที่ทำการ และ Password เป็น 1234"
    )

    with st.form("login_form"):
        username = st.text_input("Username").strip()
        password = st.text_input("Password", type="password").strip()
        submitted = st.form_submit_button("เข้าสู่ระบบ")

    if not submitted:
        return

    admin_user, admin_pass = get_admin_credentials()

    if username == admin_user and password == admin_pass:
        st.session_state["auth"] = {"role": "admin", "user": username}
        st.rerun()
    elif username and password == OFFICE_PASSWORDS:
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
        st.markdown(f"**สิทธิ์:** `{'Admin' if role == 'admin' else 'ที่ทำการ'}`")

        gid = DEFAULT_GID
        worksheet_name = ""

        if role == "admin":
            st.divider()
            st.subheader("ตั้งค่าการดึงข้อมูล (Admin)")
            gid = st.text_input("GID ของชีต", value=DEFAULT_GID).strip() or DEFAULT_GID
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
            del st.session_state["auth"]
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
        st.error("ไม่พบคอลัมน์รหัสในชีต (รองรับ: รหัส, รหัสไปรษณีย์, รหัสที่ทำการ)")
        st.dataframe(df.head(5), use_container_width=True)
        return

    df[code_col] = df[code_col].astype(str).str.strip()

    selected_code = "ทั้งหมด"
    if role == "admin":
        codes = ["ทั้งหมด"] + sorted([c for c in df[code_col].unique() if c != ""])
        selected_code = st.selectbox(f"กรองตาม {code_col}", codes)
        view_df = df if selected_code == "ทั้งหมด" else df[df[code_col] == selected_code]
    else:
        exact_match = df[df[code_col] == user]
        prefix_match = df[df[code_col].str.startswith(user)]
        view_df = exact_match if not exact_match.empty else prefix_match
        if view_df.empty:
            st.warning(f"ไม่พบข้อมูลของ `{user}` ในคอลัมน์ `{code_col}`")
            return

    col1, col2 = st.columns(2)
    col1.metric("จำนวนแถวที่แสดง", len(view_df))
    col2.metric("รหัสที่ดู", selected_code if role == "admin" else user)

    st.dataframe(view_df, use_container_width=True)

    if role == "admin":
        st.caption(
            f"ลิงก์ต้นฉบับ: https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?gid={gid}#gid={gid}"
        )


if __name__ == "__main__":
    main()
