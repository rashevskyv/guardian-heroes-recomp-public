package org.ghrecomp;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.provider.Settings;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.File;

/* First screen: storage access and the game files, checked before the game
 * starts. Built in code: the APK has no layout resources. */
public class GhLauncher extends Activity {
    /* Config, logs, saves and the game live here and stay after an uninstall. */
    static final File DIR = new File(Environment.getExternalStorageDirectory(), "GuardianHeroes");

    private TextView status;
    private Button grant, start;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        int pad = (int) (16 * getResources().getDisplayMetrics().density);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(pad, pad, pad, pad);

        status = new TextView(this);
        status.setTextSize(15);
        status.setPadding(0, 0, 0, pad);
        col.addView(status);

        grant = new Button(this);
        grant.setText("Allow all files access");
        grant.setOnClickListener(v -> askStorage());
        col.addView(grant);

        start = new Button(this);
        start.setText("Start");
        start.setOnClickListener(v -> startActivity(new Intent(this, GhActivity.class)));
        col.addView(start);

        ScrollView sv = new ScrollView(this);
        sv.setFitsSystemWindows(true);
        sv.addView(col);
        setContentView(sv);
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
    }

    private void askStorage() {
        try {
            startActivity(new Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                    Uri.parse("package:" + getPackageName())));
        } catch (Exception e) {
            startActivity(new Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION));
        }
    }

    private void refresh() {
        boolean storage = Environment.isExternalStorageManager();
        File xex = new File(DIR, "game/default.xex"), media = new File(DIR, "game/media");
        boolean game = storage && xex.isFile() && media.isDirectory();
        if (storage)
            new File(DIR, "game").mkdirs();         /* so the user sees where the files go */
        boolean vulkan = getPackageManager().hasSystemFeature(
                PackageManager.FEATURE_VULKAN_HARDWARE_VERSION, 0x401000);

        StringBuilder s = new StringBuilder();
        s.append(storage ? "\u2713 All files access\n"
                : "\u2717 All files access: needed for the game folder, the saves and the logs\n");
        if (game)
            s.append("\u2713 Game found: ").append(DIR).append("/game\n");
        else
            s.append("\u2717 No game files. Copy your own unpacked game so that these exist:\n   ")
                    .append(xex).append("\n   ").append(media).append("/\n");
        s.append(vulkan ? "\u2713 Vulkan 1.1\n"
                : "! The system does not report Vulkan 1.1; the game will probably not start\n");
        s.append("\nControls: on screen, or a gamepad (the on-screen pad hides while one is connected; "
                + "a touch shows it).\nStart and Back together open the settings.\n"
                + "The phone's own Back, pressed twice, quits.\n\nLogs: ").append(DIR).append("/logs");
        status.setText(s);
        grant.setEnabled(!storage);
        start.setEnabled(game);
    }
}
