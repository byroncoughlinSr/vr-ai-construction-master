package com.byroncoughlin.vr_construction_quest

import android.util.Log
import androidx.core.net.toUri
import com.meta.spatial.core.Entity
import com.meta.spatial.core.Pose
import com.meta.spatial.core.Quaternion
import com.meta.spatial.core.Vector3
import com.meta.spatial.toolkit.AppSystemActivity
import com.meta.spatial.toolkit.Box
import com.meta.spatial.toolkit.Grabbable
import com.meta.spatial.toolkit.GrabbableType
import com.meta.spatial.toolkit.Hittable
import com.meta.spatial.toolkit.Mesh
import com.meta.spatial.toolkit.MeshCollision
import com.meta.spatial.toolkit.SupportsLocomotion
import com.meta.spatial.toolkit.Transform
import com.meta.spatial.toolkit.TransformParent
import com.meta.spatial.toolkit.Visible
import org.json.JSONArray
import org.json.JSONObject

/**
 * Builds the furniture from the geometry's "furniture" object (vr_furniture.py):
 * "meshes" (low-poly pieces in metres, base on the floor, front toward +z), "pieces"
 * that place them in the rooms, and "models" (.glb pieces made from photos). It is
 * drawn like the plants, through [MeshInstances]; [clear] removes it all.
 *
 * A piece with a "ref" (which item of the plan it is) can be picked up and put down:
 * an invisible box round the whole piece holds the [Grabbable] and its color groups
 * follow it, so any part of it can be grabbed. [poll], each frame, notices one being
 * let go, stands it upright on its floor and reports where it is through [onMoved]
 * (world metres, the geometry's yaw), to be saved. A quick grab that hardly moves it
 * (a tap) turns it a quarter round in place instead.
 */
class FurnitureBuilder(activity: AppSystemActivity) {
    companion object {
        private const val TAG = "FurnitureBuilder"
        private const val SCALE = HouseGenerator.SCALE
        /** A grab let go within this long (ms) and this near where it started (m) is a tap: turn 90°. */
        private const val TAP_MS = 350L
        private const val TAP_M = 0.05f
        private const val TAP_TURN_DEG = 90f
    }

    private class Movable(val entity: Entity, val ref: JSONObject, val floorY: Float) {
        var held = false
        var grabbedAt = 0L
        var startPose = Pose()
    }

    private val entities = mutableListOf<Entity>()
    private val movable = mutableListOf<Movable>()
    private val instances = MeshInstances(activity, "furniture", roughness = 0.8f)

    /** Called on the UI thread when a piece is put down: (its ref, x, z, yaw). */
    var onMoved: ((JSONObject, Float, Float, Float) -> Unit)? = null

    fun build(furniture: JSONObject) {
        clear()
        val meshes = furniture.optJSONObject("meshes") ?: JSONObject()
        val pieces = furniture.optJSONArray("pieces") ?: JSONArray()
        for (i in 0 until pieces.length()) {
            val piece = pieces.getJSONObject(i)
            val parts = instances.buildInstance(piece, meshes)
            // A rug lies on the floor: the teleport ray stops on it, so it must take the teleport.
            if (piece.optString("type") == "rug") parts.forEach { it.setComponent(SupportsLocomotion()) }
            entities += parts
            val handle = grabBox(piece, parts)?.also { entities += it }
            movableFrom(piece, listOfNotNull(handle) + parts)
        }
        val models = furniture.optJSONArray("models") ?: JSONArray()
        for (i in 0 until models.length()) {
            val model = models.getJSONObject(i)
            instances.buildModel(model)?.let {
                entities.add(it)
                movableFrom(model, listOf(it))
            }
        }
        Log.i(
            TAG,
            "🛋️ Furniture built: ${pieces.length()} pieces (${instances.meshCount} meshes), " +
                "${models.length()} photo models, ${movable.size} movable",
        )
    }

    /**
     * An invisible box round a movable piece, where its first part stands: the grab handle,
     * so a ray hitting any side of the piece takes all of it (not only one color group).
     */
    private fun grabBox(piece: JSONObject, parts: List<Entity>): Entity? {
        if (piece.optJSONObject("ref") == null) return null
        val (lo, hi) = instances.bounds(piece) ?: return null
        val pose = parts.firstOrNull()?.tryGetComponent<Transform>()?.transform ?: return null
        return Entity.create().apply {
            setComponent(Mesh(mesh = "mesh://box".toUri()))
            setComponent(Box(lo, hi))
            setComponent(Transform(pose))
            setComponent(Visible(false))
            setComponent(Hittable(MeshCollision.LineTest_IgnoreVisible))
        }
    }

    /** True when [entity] is what picks up a piece of furniture. */
    fun isHandle(entity: Entity) = movable.any { it.entity == entity }

    private fun movableFrom(json: JSONObject, parts: List<Entity>) {
        val ref = json.optJSONObject("ref") ?: return
        val handle = parts.firstOrNull() ?: return
        handle.setComponent(Grabbable(enabled = true, type = GrabbableType.PIVOT_Y))
        for (part in parts.drop(1)) {
            part.setComponent(Transform(Pose()))
            part.setComponent(TransformParent(handle))
        }
        val floorY = json.optJSONObject("position")?.optDouble("y", 0.0)?.toFloat() ?: 0f
        movable += Movable(handle, ref, floorY * SCALE)
    }

    /** Once a frame: a piece let go since the last frame is set upright on its floor and reported. */
    fun poll() {
        for (m in movable) {
            if (m.entity.tryGetComponent<Grabbable>()?.isGrabbed == true) {
                if (!m.held) {
                    m.held = true
                    m.grabbedAt = System.currentTimeMillis()
                    m.startPose = m.entity.tryGetComponent<Transform>()?.transform ?: Pose()
                }
                continue
            }
            if (!m.held) continue
            m.held = false
            val held = m.entity.tryGetComponent<Transform>()?.transform ?: continue
            val start = m.startPose
            val dx = held.t.x - start.t.x
            val dz = held.t.z - start.t.z
            val tap = System.currentTimeMillis() - m.grabbedAt < TAP_MS && dx * dx + dz * dz < TAP_M * TAP_M
            // A tap turns it where it stood (the grab itself may have swung it to face the hand).
            val pose = if (tap) start else held
            val yaw = pose.q.toEuler().y + if (tap) TAP_TURN_DEG else 0f
            m.entity.setComponent(Transform(Pose(Vector3(pose.t.x, m.floorY, pose.t.z), Quaternion(0f, yaw, 0f))))
            Log.i(
                TAG,
                "🛋️ ${m.ref.optString("room")} item ${m.ref.optInt("item")} " +
                    (if (tap) "turned to ${yaw.toInt()}°" else "put down") + " at (${pose.t.x}, ${pose.t.z})",
            )
            // The geometry's yaw is the SDK's negated (HouseGenerator.yawAlong).
            onMoved?.invoke(m.ref, pose.t.x / SCALE, pose.t.z / SCALE, -yaw)
        }
    }

    fun clear() {
        entities.forEach { it.destroy() }
        entities.clear()
        movable.clear()
        instances.clear()
    }
}
