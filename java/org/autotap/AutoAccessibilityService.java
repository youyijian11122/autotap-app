package org.autotap;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.graphics.Path;
import android.os.Build;
import android.view.accessibility.AccessibilityEvent;

public class AutoAccessibilityService extends AccessibilityService {
    public static AutoAccessibilityService instance;

    @Override
    public void onServiceConnected() {
        super.onServiceConnected();
        instance = this;
    }

    @Override
    public void onDestroy() {
        if (instance == this) instance = null;
        super.onDestroy();
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {}

    @Override
    public void onInterrupt() {}

    public static boolean tap(float x, float y, int durationMs) {
        if (instance == null) return false;
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) return false;
        if (durationMs < 20) durationMs = 20;
        if (durationMs > 60000) durationMs = 60000;

        Path path = new Path();
        path.moveTo(x, y);
        GestureDescription.StrokeDescription stroke =
                new GestureDescription.StrokeDescription(path, 0, durationMs);
        GestureDescription gesture =
                new GestureDescription.Builder().addStroke(stroke).build();
        return instance.dispatchGesture(gesture, null, null);
    }

    public static boolean swipe(float x1, float y1, float x2, float y2, int durationMs) {
        return swipeAdvanced(x1, y1, x2, y2, 0, durationMs, 0);
    }

    /**
     * 三段滑动：
     * pressMs   按下起点停留
     * swipeMs   滑动过程
     * releaseMs 到达终点后停留再松开
     */
    public static boolean swipeAdvanced(
            float x1, float y1,
            float x2, float y2,
            int pressMs, int swipeMs, int releaseMs
    ) {
        if (instance == null) return false;
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) return false;

        if (pressMs < 0) pressMs = 0;
        if (swipeMs < 40) swipeMs = 40;
        if (releaseMs < 0) releaseMs = 0;
        if (pressMs > 60000) pressMs = 60000;
        if (swipeMs > 60000) swipeMs = 60000;
        if (releaseMs > 60000) releaseMs = 60000;

        try {
            GestureDescription.StrokeDescription stroke;

            if (pressMs > 20) {
                // 起点停留：极短 0.5px 位移保持触摸不抬起
                Path p1 = new Path();
                p1.moveTo(x1, y1);
                p1.lineTo(x1 + 0.5f, y1);
                stroke = new GestureDescription.StrokeDescription(p1, 0, pressMs, true);

                Path p2 = new Path();
                p2.moveTo(x1 + 0.5f, y1);
                p2.lineTo(x2, y2);
                stroke = stroke.continueStroke(p2, pressMs, swipeMs, releaseMs > 20);

                if (releaseMs > 20) {
                    Path p3 = new Path();
                    p3.moveTo(x2, y2);
                    p3.lineTo(x2 + 0.5f, y2);
                    stroke = stroke.continueStroke(p3, pressMs + swipeMs, releaseMs, false);
                }
            } else {
                Path p2 = new Path();
                p2.moveTo(x1, y1);
                p2.lineTo(x2, y2);
                stroke = new GestureDescription.StrokeDescription(p2, 0, swipeMs, releaseMs > 20);

                if (releaseMs > 20) {
                    Path p3 = new Path();
                    p3.moveTo(x2, y2);
                    p3.lineTo(x2 + 0.5f, y2);
                    stroke = stroke.continueStroke(p3, swipeMs, releaseMs, false);
                }
            }

            GestureDescription gesture =
                    new GestureDescription.Builder().addStroke(stroke).build();
            return instance.dispatchGesture(gesture, null, null);
        } catch (Exception e) {
            e.printStackTrace();
            return false;
        }
    }
}