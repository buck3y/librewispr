package sotto.android

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.ImageFormat
import android.graphics.SurfaceTexture
import android.hardware.camera2.CameraAccessException
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.media.ImageReader
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.util.Size
import android.view.Surface
import android.view.TextureView
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContract
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import sotto.android.ui.Btn
import sotto.android.ui.Look
import sotto.android.ui.Note
import sotto.android.ui.Themed
import sotto.android.ui.Title
import sotto.android.ui.look

/**
 * The camera, for the QR code that another device shows. The picture is looked at on the phone, and never kept. The camera is on only while this is on the screen.
 * The code has a key in it, so it is read here and not handed over by another app.
 */
class ScanActivity : ComponentActivity() {
    /** Null: nothing was scanned. */
    class Scan : ActivityResultContract<Unit, String?>() {
        override fun createIntent(context: Context, input: Unit) = Intent(context, ScanActivity::class.java)
        override fun parseResult(resultCode: Int, intent: Intent?) = intent?.getStringExtra(LINK)?.takeIf { resultCode == RESULT_OK }
    }

    private var says by mutableStateOf("")
    private var camera: CameraDevice? = null
    private var reader: ImageReader? = null
    private var thread: HandlerThread? = null
    private var texture: SurfaceTexture? = null
    private var visible = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val colours = Palette.of(app.prefs.theme, LocalConfiguration.current)
            SideEffect { bars(colours) }
            Themed(remember(colours) { Look(colours, assets) }) {
                Box(Modifier.fillMaxSize().background(look.paper).safeDrawingPadding(), Alignment.TopCenter) {
                    Column(Modifier.padding(22.dp, 26.dp), Arrangement.spacedBy(16.dp)) {
                        Title("Scan the code")
                        Note("It's on the screen of your other device, in Settings under Devices, after \"Connect another device\".", size = 15)
                        val shape = RoundedCornerShape(22.dp)
                        AndroidView({ context -> TextureView(context).also { it.surfaceTextureListener = watch } }, Modifier.weight(1f, fill = false).fillMaxWidth().aspectRatio(3f / 4).clip(shape).border(1.dp, look.line, shape))
                        if (says.isNotEmpty()) Note(says, color = look.bad)
                        Btn("Cancel") { finish() }
                    }
                }
            }
        }
    }

    private val watch = object : TextureView.SurfaceTextureListener {
        override fun onSurfaceTextureAvailable(surface: SurfaceTexture, width: Int, height: Int) {
            texture = surface
            begin()
        }
        override fun onSurfaceTextureSizeChanged(surface: SurfaceTexture, width: Int, height: Int) {}
        override fun onSurfaceTextureUpdated(surface: SurfaceTexture) {}
        override fun onSurfaceTextureDestroyed(surface: SurfaceTexture): Boolean {
            end()
            texture = null
            return true
        }
    }

    override fun onStart() {
        super.onStart()
        visible = true
        begin()
    }

    override fun onStop() {
        super.onStop()
        visible = false
        end()
    }

    @SuppressLint("MissingPermission") // whoever opens this has asked for it, and otherwise there's an exception
    private fun begin() {
        val surface = texture ?: return
        if (!visible || camera != null || reader != null) return
        val manager = getSystemService(CameraManager::class.java)
        try {
            val id = manager.cameraIdList.minByOrNull { if (manager.getCameraCharacteristics(it).get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK) 0 else 1 }
                ?: return fail("This phone has no camera")
            val sizes = manager.getCameraCharacteristics(id).get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)!!.getOutputSizes(ImageFormat.YUV_420_888)
            // Three by four like the frame on the screen, and just sharp enough for a code.
            val size = sizes.filter { it.width * 3 == it.height * 4 }.ifEmpty { sizes.toList() }.minBy { kotlin.math.abs(it.width - 1280) }
            surface.setDefaultBufferSize(size.width, size.height)
            val worker = HandlerThread("sotto-scan").apply { start() }.also { thread = it }
            val handler = Handler(worker.looper)
            val images = ImageReader.newInstance(size.width, size.height, ImageFormat.YUV_420_888, 2).also { reader = it }
            images.setOnImageAvailableListener({ from ->
                from.acquireLatestImage()?.use { image ->
                    val plane = image.planes[0]
                    val bright = ByteArray(plane.buffer.remaining()).also(plane.buffer::get)
                    read(bright, plane.rowStride, Size(image.width, image.height))?.let { runOnUiThread { found(it) } }
                }
            }, handler)
            manager.openCamera(id, object : CameraDevice.StateCallback() {
                override fun onOpened(opened: CameraDevice) {
                    if (!visible) return opened.close()
                    camera = opened
                    show(opened, listOf(Surface(surface), images.surface), handler)
                }
                override fun onDisconnected(gone: CameraDevice) = gone.close()
                override fun onError(broken: CameraDevice, error: Int) {
                    broken.close()
                    fail("The camera doesn't work right now")
                }
            }, mainExecutorHandler)
        } catch (e: CameraAccessException) {
            fail("The camera is in use, or switched off")
        } catch (e: SecurityException) {
            fail("$appName may not use the camera")
        }
    }
    private val mainExecutorHandler by lazy { Handler(mainLooper) }

    @Suppress("DEPRECATION") // the new way does the same, and isn't there on Android 9 with a handler
    private fun show(camera: CameraDevice, to: List<Surface>, handler: Handler) = camera.createCaptureSession(to, object : CameraCaptureSession.StateCallback() {
        override fun onConfigured(session: CameraCaptureSession) {
            val request = camera.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW).apply {
                to.forEach(::addTarget)
                set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE)
            }.build()
            runCatching { session.setRepeatingRequest(request, null, handler) }.onFailure { fail("The camera doesn't work right now") }
        }
        override fun onConfigureFailed(session: CameraCaptureSession) = fail("The camera doesn't work right now")
    }, mainExecutorHandler)

    private fun fail(why: String) {
        says = "$why. You can type the code instead."
    }

    private fun end() {
        camera?.close()
        camera = null
        reader?.close()
        reader = null
        thread?.quitSafely()
        thread = null
    }

    private fun found(text: String) {
        if (isFinishing) return
        if (!text.startsWith("sotto:")) {
            says = "That isn't a code from $appName"
            return
        }
        setResult(Activity.RESULT_OK, Intent().putExtra(LINK, text))
        finish()
    }

    companion object {
        private const val LINK = "link"
        private val HINTS = mapOf(DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE), DecodeHintType.TRY_HARDER to true)

        /** What a QR code in a picture says, or null. [bright]: how bright each point is, [row] bytes for each line. */
        fun read(bright: ByteArray, row: Int, size: Size): String? = try {
            QRCodeReader().decode(BinaryBitmap(HybridBinarizer(PlanarYUVLuminanceSource(bright, row, size.height, 0, 0, size.width, size.height, false))), HINTS).text
        } catch (e: ReaderException) {
            null
        }
    }
}
