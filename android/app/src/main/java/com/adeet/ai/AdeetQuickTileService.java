package com.adeet.ai;

import android.content.Intent;
import android.os.Build;
import android.provider.Settings;
import android.service.quicksettings.Tile;
import android.service.quicksettings.TileService;

/**
 * Android Quick Settings Tile to manually toggle the hidden-by-default Floating Adeet AI Orb.
 */
public class AdeetQuickTileService extends TileService {

    @Override
    public void onStartListening() {
        super.onStartListening();
        Tile tile = getQsTile();
        if (tile != null) {
            tile.setLabel("Adeet Orb");
            tile.setState(FloatingOverlayService.isOrbActive() ? Tile.STATE_ACTIVE : Tile.STATE_INACTIVE);
            tile.updateTile();
        }
    }

    @Override
    public void onClick() {
        super.onClick();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(this)) {
            Intent i = new Intent(this, MainActivity.class);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            startActivityAndCollapse(i);
            return;
        }
        Intent ov = new Intent(this, FloatingOverlayService.class);
        if (FloatingOverlayService.isOrbActive()) {
            ov.setAction(FloatingOverlayService.ACTION_HIDE);
        } else {
            ov.setAction(FloatingOverlayService.ACTION_SHOW_ORB);
        }
        startService(ov);
        Tile tile = getQsTile();
        if (tile != null) {
            tile.setState(FloatingOverlayService.isOrbActive() ? Tile.STATE_INACTIVE : Tile.STATE_ACTIVE);
            tile.updateTile();
        }
    }
}
