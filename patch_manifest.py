import glob
import os


def clean_xml_text(path):
    raw = open(path, "rb").read()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    text = raw.decode("utf-8", errors="ignore")
    text = text.lstrip("\ufeff \t\r\n")
    idx_xml = text.find("<?xml")
    idx_tag = text.find("<accessibility-service")
    if idx_xml != -1:
        text = text[idx_xml:]
    elif idx_tag != -1:
        text = text[idx_tag:]
    return text.rstrip() + "\n"


def patch_manifest_file(path):
    with open(path, encoding="utf-8") as f:
        txt = f.read()

    acc_svc = """
    <service
        android:name="org.autotap.AutoAccessibilityService"
        android:permission="android.permission.BIND_ACCESSIBILITY_SERVICE"
        android:exported="true">
        <intent-filter>
            <action android:name="android.accessibilityservice.AccessibilityService" />
        </intent-filter>
        <meta-data
            android:name="android.accessibilityservice"
            android:resource="@xml/accessibility_service_config" />
    </service>
    """

    cap_svc = """
    <service
        android:name="org.autotap.ScreenCaptureService"
        android:foregroundServiceType="mediaProjection"
        android:exported="false" />
    """

    idx = txt.rfind("</application>")
    if idx == -1:
        print("no </application> in:", path)
        return

    insert = ""
    changed = False

    if "org.autotap.AutoAccessibilityService" not in txt:
        insert += acc_svc
        changed = True

    if "org.autotap.ScreenCaptureService" not in txt:
        insert += cap_svc
        changed = True

    if changed:
        txt = txt[:idx] + insert + "\n" + txt[idx:]
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        print("patched:", path)
    else:
        print("already patched:", path)


def main():
    xml_src = os.path.abspath("res/xml/accessibility_service_config.xml")
    if not os.path.exists(xml_src):
        raise FileNotFoundError(xml_src)

    clean_xml = clean_xml_text(xml_src)

    dist_main_dirs = glob.glob(".buildozer/**/dists/*/src/main", recursive=True)
    for main_dir in dist_main_dirs:
        res_xml_dir = os.path.join(main_dir, "res", "xml")
        os.makedirs(res_xml_dir, exist_ok=True)
        dst = os.path.join(res_xml_dir, "accessibility_service_config.xml")
        with open(dst, "w", encoding="utf-8", newline="\n") as f:
            f.write(clean_xml)
        print("copied clean xml ->", dst, "size:", os.path.getsize(dst))

    manifest_files = set(
        glob.glob(".buildozer/**/AndroidManifest.tmpl.xml", recursive=True)
        + glob.glob(".buildozer/**/dists/*/src/main/AndroidManifest.xml", recursive=True)
    )
    print("manifest files:", manifest_files)
    for p in manifest_files:
        patch_manifest_file(p)


if __name__ == "__main__":
    main()