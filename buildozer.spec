[app]

title = 图片点击助手
package.name = autotap
package.domain = org.autotap

source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,xml,java

version = 0.1

# 只编 arm64 会快很多；需要旧手机再加 armeabi-v7a
requirements = python3,kivy,numpy,opencv,pyjnius,android

orientation = portrait
fullscreen = 0

android.api = 33
android.minapi = 24
android.ndk = 25b
android.archs = arm64-v8a

android.permissions = READ_EXTERNAL_STORAGE,FOREGROUND_SERVICE

android.add_src = java
android.add_resources = res/xml/accessibility_service_config.xml:xml

android.logcat_filters = *:S python:D

[buildozer]
log_level = 2
warn_on_root = 1