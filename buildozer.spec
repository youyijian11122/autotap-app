[app]

title = 图片点击助手
package.name = autotap
package.domain = org.autotap

source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,xml,java

version = 0.1

requirements = python3==3.13.9,hostpython3==3.13.9,kivy,pyjnius,android

orientation = portrait
fullscreen = 0

android.api = 33
android.minapi = 24
android.ndk = 28c
android.ndk_api = 24
android.archs = arm64-v8a

android.accept_sdk_license = True
android.build_tools_version = 34.0.0

android.permissions = READ_EXTERNAL_STORAGE,FOREGROUND_SERVICE

android.add_src = java
#android.add_resources = res/xml/accessibility_service_config.xml:xml/accessibility_service_config.xml

android.logcat_filters = *:S python:D

p4a.branch = develop

[buildozer]
log_level = 2
warn_on_root = 1
