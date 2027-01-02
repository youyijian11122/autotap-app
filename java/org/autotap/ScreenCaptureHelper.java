package org.autotap;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Handler;
import android.os.Looper;
import android.util.DisplayMetrics;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.ByteBuffer;

public class ScreenCaptureHelper {
    private static final int REQUEST_CODE = 1001;

    private static MediaProjection projection;
    private static ImageReader reader;
    private static VirtualDisplay virtualDisplay;
    private static int width = 0;
    private static int height = 0;
    private static int density = 0;

    public static int getScreenWidth() {
        return width;
    }

    public static int getScreenHeight() {
        return height;
    }

    public static void requestCapture(Activity activity) {
        DisplayMetrics dm = activity.getResources().getDisplayMetrics();
        width = dm.widthPixels;
        height = dm.heightPixels;
        density = dm.densityDpi;

        MediaProjectionManager manager =
                (MediaProjectionManager) activity.getSystemService(Context.MEDIA_PROJECTION_SERVICE);
        activity.startActivityForResult(manager.createScreenCaptureIntent(), REQUEST_CODE);
    }

    public static void onResult(int resultCode, Intent data) {
        if (resultCode != Activity.RESULT_OK || data == null) {
            return;
        }
        Activity activity = org.kivy.android.PythonActivity.mActivity;

        try {
            ScreenCaptureService.start(activity);
            Thread.sleep(150);
        } catch (Exception e) {
            e.printStackTrace();
        }

        MediaProjectionManager manager =
                (MediaProjectionManager) activity.getSystemService(Context.MEDIA_PROJECTION_SERVICE);

        projection = manager.getMediaProjection(resultCode, data);

        projection.registerCallback(new MediaProjection.Callback() {
            @Override
            public void onStop() {
                super.onStop();
            }
        }, new Handler(Looper.getMainLooper()));

        reader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 2);
        virtualDisplay = projection.createVirtualDisplay(
                "autotap-screen",
                width,
                height,
                density,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                reader.getSurface(),
                null,
                new Handler(Looper.getMainLooper())
        );
    }

    public static boolean captureGray(String path, int targetW) {
        if (reader == null || width <= 0 || height <= 0) return false;

        Image image = null;
        Bitmap bmp = null;
        Bitmap cropped = null;
        Bitmap scaled = null;

        try {
            for (int i = 0; i < 15 && image == null; i++) {
                image = reader.acquireLatestImage();
                if (image == null) Thread.sleep(20);
            }
            if (image == null) return false;

            Image.Plane plane = image.getPlanes()[0];
            ByteBuffer buffer = plane.getBuffer();
            int pixelStride = plane.getPixelStride();
            int rowStride = plane.getRowStride();
            int rowPadding = rowStride - pixelStride * width;

            int bmpWidth = width + rowPadding / pixelStride;
            bmp = Bitmap.createBitmap(bmpWidth, height, Bitmap.Config.ARGB_8888);
            bmp.copyPixelsFromBuffer(buffer);
            cropped = Bitmap.createBitmap(bmp, 0, 0, width, height);

            int targetH = Math.max(1, height * targetW / width);
            scaled = Bitmap.createScaledBitmap(cropped, targetW, targetH, true);

            int[] pixels = new int[targetW * targetH];
            scaled.getPixels(pixels, 0, targetW, 0, 0, targetW, targetH);

            byte[] gray = new byte[targetW * targetH];
            for (int i = 0; i < pixels.length; i++) {
                int p = pixels[i];
                int r = (p >> 16) & 0xFF;
                int g = (p >> 8) & 0xFF;
                int b = p & 0xFF;
                gray[i] = (byte) ((r * 77 + g * 150 + b * 29) >> 8);
            }

            File file = new File(path);
            File parent = file.getParentFile();
            if (parent != null && !parent.exists()) parent.mkdirs();

            FileOutputStream out = new FileOutputStream(file);
            try {
                out.write(gray);
            } finally {
                out.close();
            }
            return true;

        } catch (Exception e) {
            e.printStackTrace();
            return false;
        } finally {
            if (image != null) image.close();
            if (bmp != null) bmp.recycle();
            if (cropped != null) cropped.recycle();
            if (scaled != null) scaled.recycle();
        }
    }
}