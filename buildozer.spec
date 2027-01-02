[app]

title = 图片点击助手
package.name = autotap
package.domain = org.autotap

source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,xml,java,ttf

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

android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,FOREGROUND_SERVICE,POST_NOTIFICATIONS,MANAGE_EXTERNAL_STORAGE

android.add_src = java
android.add_resources = res/xml:xml

android.logcat_filters = *:S python:D

p4a.branch = develop

[buildozer]
log_level = 1
warn_on_root = 1