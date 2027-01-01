import glob

def main():
    paths = glob.glob(".buildozer/**/AndroidManifest.tmpl.xml", recursive=True)
    print("manifest templates:", paths)

    svc = """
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

    for p in paths:
        with open(p, encoding="utf-8") as f:
            txt = f.read()

        if "org.autotap.AutoAccessibilityService" in txt:
            print("already patched:", p)
            continue

        idx = txt.rfind("</application>")
        if idx == -1:
            print("no </application> in:", p)
            continue

        txt = txt[:idx] + svc + "\n" + txt[idx:]
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)
        print("patched:", p)

if __name__ == "__main__":
    main()