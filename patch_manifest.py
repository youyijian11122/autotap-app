import glob
import os
import shutil


def main():
    xml_src = os.path.abspath("res/xml/accessibility_service_config.xml")
    if not os.path.exists(xml_src):
        raise FileNotFoundError(f"missing local xml: {xml_src}")

    # 1) 找所有 dist 的 src/main，把 xml 复制进 src/main/res/xml/
    main_dirs = glob.glob(".buildozer/**/dists/*/src/main", recursive=True)
    print("dist src/main dirs:", main_dirs)

    for main_dir in main_dirs:
        res_xml_dir = os.path.join(main_dir, "res", "xml")
        os.makedirs(res_xml_dir, exist_ok=True)

        dst = os.path.join(res_xml_dir, "accessibility_service_config.xml")
        shutil.copyfile(xml_src, dst)
        print(f"copied xml -> {dst}, exists={os.path.exists(dst)}, size={os.path.getsize(dst)}")

    # 2) 给 Manifest 模板和已生成 Manifest 注入 service
    manifest_files = set(
        glob.glob(".buildozer/**/AndroidManifest.tmpl.xml", recursive=True)
        + glob.glob(".buildozer/**/dists/*/src/main/AndroidManifest.xml", recursive=True)
    )
    print("manifest files:", manifest_files)

    services_xml = """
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

    <service
        android:name="org.autotap.ScreenCaptureService"
        android:foregroundServiceType="mediaProjection"
        android:exported="false" />
    """

    for p in manifest_files:
        with open(p, encoding="utf-8") as f:
            txt = f.read()

        changed = False

        if "org.autotap.AutoAccessibilityService" not in txt or \
           "org.autotap.ScreenCaptureService" not in txt:
            idx = txt.rfind("</application>")
            if idx != -1:
                txt = txt[:idx] + services_xml + "\n" + txt[idx:]
                changed = True

        if changed:
            with open(p, "w", encoding="utf-8") as f:
                f.write(txt)
            print("patched manifest:", p)
        else:
            print("already patched manifest:", p)


if __name__ == "__main__":
    main()
