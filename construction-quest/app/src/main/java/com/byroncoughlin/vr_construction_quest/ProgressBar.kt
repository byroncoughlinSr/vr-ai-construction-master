package com.byroncoughlin.vr_construction_quest

import android.util.Log
import androidx.core.net.toUri
import com.meta.spatial.core.Color4
import com.meta.spatial.core.Entity
import com.meta.spatial.core.Pose
import com.meta.spatial.core.Vector3
import com.meta.spatial.toolkit.Material
import com.meta.spatial.toolkit.Mesh
import com.meta.spatial.toolkit.Transform
import com.meta.spatial.toolkit.Visible

/**
 * The image-generation progress bar: a dark background box and a fill box that grows
 * from its left edge, both in world space at [position]. Created on first use.
 */
class VRProgressBar(
    private val width: Float = 1.0f,
    private val height: Float = 0.05f,
    private val depth: Float = 0.02f,
    private val position: Vector3 = Vector3(0f, 1.5f, -1.0f),
) {
    companion object {
        private const val TAG = "ProgressBar"
        /** The fill's narrowest width (m): a box needs some size. */
        private const val MIN_FILL = 0.002f
    }

    /** What the fill's colour says. */
    enum class ProgressState(val color: Color4) {
        GENERATING(Color4(0.2f, 0.8f, 0.3f, 1.0f)),
        COMPLETE(Color4(0.3f, 1.0f, 0.3f, 1.0f)),
        ERROR(Color4(1.0f, 0.3f, 0.3f, 1.0f)),
    }

    private var backgroundBar: Entity? = null
    private var fillBar: Entity? = null

    /** Create both entities, hidden, the first time the bar is used. */
    private fun ensureCreated() {
        if (backgroundBar != null) return
        backgroundBar = bar(position, Vector3(width, height, depth), Color4(0.3f, 0.3f, 0.3f, 0.8f))
        fillBar = bar(fillBarPosition(0f), Vector3(MIN_FILL, height, depth), ProgressState.GENERATING.color)
        Log.i(TAG, "📊 Progress bar created at $position")
    }

    /** One hidden, unlit box of [size] centred at [at]. */
    private fun bar(at: Vector3, size: Vector3, color: Color4) = Entity.create().apply {
        setComponent(Transform(Pose(t = at)))
        setComponent(Mesh(mesh = "mesh://box".toUri()))
        setComponent(centeredBox(size))
        setComponent(Material().apply {
            baseColor = color
            unlit = true
        })
        setComponent(Visible(false))
    }

    /** The fill's centre for [progress] (0–1), just in front of the background. */
    private fun fillBarPosition(progress: Float): Vector3 {
        val fillWidth = width * progress
        return Vector3(position.x - width / 2f + fillWidth / 2f, position.y, position.z + depth / 2f + 0.001f)
    }

    /** Show the bar. */
    fun show() {
        ensureCreated()
        backgroundBar?.setComponent(Visible(true))
        fillBar?.setComponent(Visible(true))
    }

    /** Hide the bar (it can be shown again). */
    fun hide() {
        backgroundBar?.setComponent(Visible(false))
        fillBar?.setComponent(Visible(false))
    }

    /** Fill [percentage] (0–100, clamped) of the bar. */
    fun setProgressPercentage(percentage: Int) {
        ensureCreated()
        val progress = (percentage / 100f).coerceIn(0f, 1f)
        fillBar?.setComponent(Transform(Pose(t = fillBarPosition(progress))))
        fillBar?.setComponent(centeredBox(Vector3(maxOf(width * progress, MIN_FILL), height, depth)))
    }

    /** Empty the bar. */
    fun reset() = setProgressPercentage(0)

    /** Colour the fill for [state]. */
    fun setStateColor(state: ProgressState) {
        ensureCreated()
        fillBar?.let { bar ->
            val m = bar.tryGetComponent<Material>() ?: Material()
            m.baseColor = state.color
            bar.setComponent(m)
        }
    }

    /** Remove both entities. */
    fun destroy() {
        fillBar?.destroy()
        backgroundBar?.destroy()
        fillBar = null
        backgroundBar = null
    }
}
