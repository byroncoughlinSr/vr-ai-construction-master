package com.byroncoughlin.vr_construction_quest

import android.util.Log
import androidx.core.net.toUri
import com.meta.spatial.core.Entity
import com.meta.spatial.core.Pose
import com.meta.spatial.core.Quaternion
import com.meta.spatial.core.Vector3
import com.meta.spatial.toolkit.AppSystemActivity
import com.meta.spatial.toolkit.Box
import com.meta.spatial.toolkit.Hittable
import com.meta.spatial.toolkit.Mesh
import com.meta.spatial.toolkit.MeshCollision
import com.meta.spatial.toolkit.SupportsLocomotion
import com.meta.spatial.toolkit.Transform
import com.meta.spatial.toolkit.TransformParent
import com.meta.spatial.toolkit.Visible
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.sin

/**
 * The furniture from the geometry's "furniture" object (vr_furniture.py): "meshes"
 * (low-poly pieces in metres, base on the floor, front toward +z), "pieces" placing
 * them and "models" (.glb pieces made from photos), drawn through [MeshInstances].
 *
 * A piece with a "ref" (the plan item it is) can be dragged across the floor: [beginDrag]
 * when a ray aimed at it is pressed, [drag] every frame while held, [endDrag] on release.
 * The piece slides where the ray meets its floor, keeping its turn, stays inside the
 * rooms of its floor and stops exactly where it is let go; a press released almost at
 * once without moving it (a tap) turns it a quarter round instead. Chairs that came with
 * a table share its "group" and move with it. Every drop is reported through [onMoved]
 * (world metres, the geometry's yaw) to be saved.
 */
class FurnitureBuilder(activity: AppSystemActivity) {
    companion object {
        private const val TAG = "FurnitureBuilder"
        private const val SCALE = HouseGenerator.SCALE
        private const val FT_TO_M = 0.3048f
        /** Half the walls' thickness (vr_geometry_service.WALL_T): a piece stays inside the inner faces. */
        private const val WALL_T = 0.1f * SCALE
        /** A press released within this long (ms) and this near where it began (m) is a tap: turn 90°. */
        private const val TAP_MS = 350L
        private const val TAP_M = 0.05f
        private const val TAP_TURN_DEG = 90f
        /** How far along the ray the floor may be met (m); further, the piece waits where it is. */
        private const val DRAG_REACH = 20f
        /** Share of the way to the aimed spot covered each frame: steadies hand tracking's jitter. */
        private const val FOLLOW = 0.6f
    }

    /** A room's inside on one floor, world metres. */
    private class Room(val name: String, val level: Int, val x0: Float, val x1: Float, val z0: Float, val z1: Float) {
        /** Whether (x, z) is inside the room. */
        fun contains(x: Float, z: Float) = x in x0..x1 && z in z0..z1
    }

    /** One entity of a piece that moves with it: its own position and geometry yaw. */
    private class Part(val entity: Entity, var x: Float, var z: Float, var yaw: Float, val y: Float) {
        /** Stand the entity where this part says. */
        fun apply() = entity.setComponent(Transform(Pose(Vector3(x, y, z), Quaternion(0f, -yaw, 0f))))
    }

    /** A piece that can be dragged: [handle] is what a ray hits, [parts] what moves (itself included). */
    private class Movable(
        val handle: Entity,
        val ref: JSONObject,
        val level: Int,
        val halfW: Float,
        val halfD: Float,
        val turn: Float,
        val parts: List<Part>,
    ) {
        val main get() = parts.first()
    }

    /** The drag in progress. */
    private class Drag(val piece: Movable, val offsetX: Float, val offsetZ: Float, val startX: Float,
                       val startZ: Float, val startedAt: Long) {
        var moved = false
    }

    private val entities = mutableListOf<Entity>()
    private val movable = mutableListOf<Movable>()
    private val rooms = mutableListOf<Room>()
    private val instances = MeshInstances(activity, "furniture", roughness = 0.8f)
    private var drag: Drag? = null

    /** Called on the UI thread when a piece is put down: (its ref, x, z, yaw). */
    var onMoved: ((JSONObject, Float, Float, Float) -> Unit)? = null

    /** True while a piece is being dragged. */
    val dragging: Boolean get() = drag != null

    /**
     * Replace the furniture with [furniture]'s (UI thread).
     *
     * @param furniture The geometry's "furniture" object.
     * @param roomsJson The geometry's "rooms" (bounds in metres, level), which keep pieces inside.
     */
    fun build(furniture: JSONObject, roomsJson: JSONArray?) {
        clear()
        for (i in 0 until (roomsJson?.length() ?: 0)) {
            val room = roomsJson!!.getJSONObject(i)
            val b = room.optJSONObject("bounds") ?: continue
            rooms += Room(
                room.optString("name"), room.optInt("level", 0),
                b.optDouble("x0").toFloat() * SCALE + WALL_T, b.optDouble("x1").toFloat() * SCALE - WALL_T,
                b.optDouble("z0").toFloat() * SCALE + WALL_T, b.optDouble("z1").toFloat() * SCALE - WALL_T,
            )
        }
        val followers = mutableMapOf<String, MutableList<Part>>()
        val leaders = mutableListOf<Triple<JSONObject, Entity, List<Part>>>()

        /** Record [parts] of [json] as a movable piece (it has a ref and a [handle]) or a follower of its group. */
        fun collect(json: JSONObject, handle: Entity?, parts: List<Entity>) {
            if (parts.isEmpty()) return
            val p = json.getJSONObject("position")
            val y = p.optDouble("y", 0.0).toFloat() * SCALE
            val x = p.optDouble("x", 0.0).toFloat() * SCALE
            val z = p.optDouble("z", 0.0).toFloat() * SCALE
            val yaw = json.optDouble("yaw", 0.0).toFloat()
            // A grab box carries its color groups (TransformParent): only the box is moved.
            val own = (if (handle != null && handle !in parts) listOf(handle) else parts).map { Part(it, x, z, yaw, y) }
            val group = json.optString("group").takeIf { it.isNotEmpty() }
            when {
                json.optJSONObject("ref") != null && handle != null -> leaders += Triple(json, handle, own)
                group != null -> followers.getOrPut(group) { mutableListOf() } += own
            }
        }

        val meshes = furniture.optJSONObject("meshes") ?: JSONObject()
        val pieces = furniture.optJSONArray("pieces") ?: JSONArray()
        for (i in 0 until pieces.length()) {
            val piece = pieces.getJSONObject(i)
            val parts = instances.buildInstance(piece, meshes)
            // A rug lies on the floor: the teleport ray stops on it, so it must take the teleport.
            if (piece.optString("type") == "rug") parts.forEach { it.setComponent(SupportsLocomotion()) }
            entities += parts
            val handle = grabBox(piece, parts)?.also { entities += it }
            collect(piece, handle, parts)
        }
        val models = furniture.optJSONArray("models") ?: JSONArray()
        for (i in 0 until models.length()) {
            val model = models.getJSONObject(i)
            instances.buildModel(model)?.let {
                entities += it
                collect(model, it, listOf(it))
            }
        }
        for ((json, handle, own) in leaders) {
            val ref = json.getJSONObject("ref")
            val group = json.optString("group").takeIf { it.isNotEmpty() }
            movable += Movable(
                handle = handle,
                ref = ref,
                level = levelOf(ref.optString("room")),
                halfW = ref.optDouble("width", 0.0).toFloat() * FT_TO_M * SCALE / 2f,
                halfD = ref.optDouble("depth", 0.0).toFloat() * FT_TO_M * SCALE / 2f,
                turn = json.optDouble("turn", 0.0).toFloat(),
                parts = own + (group?.let { followers.remove(it) } ?: emptyList()),
            )
        }
        Log.i(TAG, "🛋️ Furniture built: ${pieces.length()} pieces (${instances.meshCount} meshes), " +
            "${models.length()} photo models, ${movable.size} movable")
    }

    /**
     * An invisible box round a movable piece's color groups, which follow it: what the ray
     * hits, so aiming at any side of the piece takes all of it.
     *
     * @return The box entity, or null for a piece that can't be moved.
     */
    private fun grabBox(piece: JSONObject, parts: List<Entity>): Entity? {
        if (piece.optJSONObject("ref") == null) return null
        val (lo, hi) = instances.bounds(piece) ?: return null
        val pose = parts.firstOrNull()?.tryGetComponent<Transform>()?.transform ?: return null
        val box = Entity.create().apply {
            setComponent(Mesh(mesh = "mesh://box".toUri()))
            setComponent(Box(lo, hi))
            setComponent(Transform(pose))
            setComponent(Visible(false))
            setComponent(Hittable(MeshCollision.LineTest_IgnoreVisible))
        }
        for (part in parts) {
            part.setComponent(Transform(Pose()))
            part.setComponent(TransformParent(box))
        }
        return box
    }

    /** The floor [roomName] is on (0 when it isn't in the house). */
    private fun levelOf(roomName: String) =
        rooms.firstOrNull { it.name.equals(roomName, ignoreCase = true) }?.level ?: 0

    /** True when [entity] is what a ray picks a piece of furniture up by. */
    fun isHandle(entity: Entity) = movable.any { it.handle == entity }

    /** Where the ray from [pose] meets the level plane at height [y], or null when it doesn't within reach. */
    private fun floorHit(pose: Pose, y: Float): Pair<Float, Float>? {
        val dir = pose.forward()
        if (dir.y > -0.02f) return null
        val t = (y - pose.t.y) / dir.y
        if (t < 0f || t > DRAG_REACH) return null
        return (pose.t.x + dir.x * t) to (pose.t.z + dir.z * t)
    }

    /**
     * Start dragging the piece [hit] picks up, aimed from [pose].
     *
     * @return True when [hit] is a piece's handle and the drag began.
     */
    fun beginDrag(hit: Entity, pose: Pose): Boolean {
        val piece = movable.firstOrNull { it.handle == hit } ?: return false
        val main = piece.main
        val (hx, hz) = floorHit(pose, main.y) ?: (main.x to main.z)
        drag = Drag(piece, main.x - hx, main.z - hz, main.x, main.z, System.currentTimeMillis())
        Log.d(TAG, "🛋️ Picked up ${piece.ref.optString("room")} item ${piece.ref.optInt("item")}")
        return true
    }

    /** Move the piece being dragged toward where the ray from [pose] meets its floor (each frame). */
    fun drag(pose: Pose) {
        val d = drag ?: return
        val main = d.piece.main
        val (hx, hz) = floorHit(pose, main.y) ?: return
        val tx = hx + d.offsetX
        val tz = hz + d.offsetZ
        val (cx, cz) = inside(d.piece, main.x + (tx - main.x) * FOLLOW, main.z + (tz - main.z) * FOLLOW, main.yaw)
            ?: return
        if (abs(cx - d.startX) > TAP_M || abs(cz - d.startZ) > TAP_M) d.moved = true
        shift(d.piece, cx - main.x, cz - main.z)
    }

    /** Let go of the piece being dragged: it stays where it is (a tap turns it 90°) and is reported. */
    fun endDrag() {
        val d = drag ?: return
        drag = null
        val piece = d.piece
        val main = piece.main
        val tap = !d.moved && System.currentTimeMillis() - d.startedAt < TAP_MS
        if (!tap && !d.moved) {
            shift(piece, d.startX - main.x, d.startZ - main.z)  // held without moving it: nothing to save
            return
        }
        if (tap) {
            shift(piece, d.startX - main.x, d.startZ - main.z)
            turn(piece, TAP_TURN_DEG)
            inside(piece, main.x, main.z, main.yaw)?.let { (cx, cz) -> shift(piece, cx - main.x, cz - main.z) }
        }
        val yaw = ((main.yaw - piece.turn) % 360f + 360f) % 360f
        Log.i(TAG, "🛋️ ${piece.ref.optString("room")} item ${piece.ref.optInt("item")} " +
            (if (tap) "turned to ${yaw.toInt()}°" else "put down") + " at (${main.x}, ${main.z})")
        onMoved?.invoke(piece.ref, main.x / SCALE, main.z / SCALE, yaw)
    }

    /**
     * Where a piece aimed at (x, z) can stand at [yaw]: inside the room on its floor that
     * holds (x, z), pushed off the walls by its turned half size (as the backend keeps it).
     *
     * @return The centre, or null when (x, z) is in no room on its floor (a wall, the yard).
     */
    private fun inside(piece: Movable, x: Float, z: Float, yaw: Float): Pair<Float, Float>? {
        val room = rooms.firstOrNull { it.level == piece.level && it.contains(x, z) } ?: return null
        val r = Math.toRadians(yaw.toDouble() - piece.turn)
        val c = abs(cos(r)).toFloat()
        val s = abs(sin(r)).toFloat()
        val ex = c * piece.halfW + s * piece.halfD
        val ez = s * piece.halfW + c * piece.halfD
        // vr_furniture._place_exact: pushed back by what sticks out past each wall.
        val cx = x + maxOf(0f, room.x0 - (x - ex)) - maxOf(0f, x + ex - room.x1)
        val cz = z + maxOf(0f, room.z0 - (z - ez)) - maxOf(0f, z + ez - room.z1)
        return cx to cz
    }

    /** Move every part of [piece] by (dx, dz). */
    private fun shift(piece: Movable, dx: Float, dz: Float) {
        for (part in piece.parts) {
            part.x += dx
            part.z += dz
            part.apply()
        }
    }

    /** Turn [piece] [deg] degrees (the geometry's yaw) about its own centre, its chairs round it. */
    private fun turn(piece: Movable, deg: Float) {
        val cx = piece.main.x
        val cz = piece.main.z
        // The geometry's yaw turns +x toward +z, so a point turns the same way.
        val r = Math.toRadians(deg.toDouble())
        val c = cos(r).toFloat()
        val s = sin(r).toFloat()
        for (part in piece.parts) {
            val ox = part.x - cx
            val oz = part.z - cz
            part.x = cx + ox * c - oz * s
            part.z = cz + ox * s + oz * c
            part.yaw = (part.yaw + deg) % 360f
            part.apply()
        }
    }

    /** Remove all the furniture (UI thread). */
    fun clear() {
        drag = null
        entities.forEach { it.destroy() }
        entities.clear()
        movable.clear()
        rooms.clear()
        instances.clear()
    }
}
