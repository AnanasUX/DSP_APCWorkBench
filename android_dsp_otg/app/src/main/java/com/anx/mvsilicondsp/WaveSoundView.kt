package com.anx.mvsilicondsp

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.Path
import android.util.AttributeSet
import android.view.View
import kotlin.math.log10
import kotlin.math.pow

class WaveSoundView @JvmOverloads constructor(
    context: Context, attrs: AttributeSet? = null
) : View(context, attrs) {

    private val bassBg = Paint().apply { color = Color.parseColor("#106D4AFF") }
    private val midBg = Paint().apply { color = Color.parseColor("#0D10B981") }
    private val trebleBg = Paint().apply { color = Color.parseColor("#10F59E0B") }
    private val dashPaint = Paint().apply {
        color = Color.parseColor("#C4B5FD")
        strokeWidth = 2f
        style = Paint.Style.STROKE
        pathEffect = DashPathEffect(floatArrayOf(10f, 10f), 0f)
    }
    private val curvePaint = Paint().apply {
        color = Color.parseColor("#6D4AFF")
        strokeWidth = 5f
        style = Paint.Style.STROKE
        isAntiAlias = true
    }
    private val labelPaint = Paint().apply {
        color = Color.parseColor("#6D4AFF")
        textSize = 26f
        isFakeBoldText = true
        isAntiAlias = true
    }

    private var wavePhase = 0.0

    private fun fx(hz: Double, w: Float): Float {
        val ratio = (log10(hz) - log10(20.0)) / (log10(20000.0) - log10(20.0))
        return (ratio * w).toFloat()
    }

    private fun dbY(db: Double, h: Float): Float = (h - ((db + 18.0) / 30.0) * h).toFloat()

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val w = width.toFloat()
        val h = height.toFloat()
        if (w <= 0f || h <= 0f) return

        val x1 = fx(180.0, w)
        val x2 = fx(2500.0, w)
        canvas.drawRect(0f, 0f, x1, h, bassBg)
        canvas.drawRect(x1, 0f, x2, h, midBg)
        canvas.drawRect(x2, 0f, w, h, trebleBg)

        labelPaint.color = Color.parseColor("#6D4AFF"); canvas.drawText("BASS", 16f, 32f, labelPaint)
        labelPaint.color = Color.parseColor("#059669"); canvas.drawText("MID", x1 + 16f, 32f, labelPaint)
        labelPaint.color = Color.parseColor("#B45309"); canvas.drawText("TREBLE", x2 + 16f, 32f, labelPaint)

        for (hz in listOf(55.0, 180.0, 2500.0)) {
            val x = fx(hz, w)
            canvas.drawLine(x, 0f, x, h, dashPaint)
        }

        val path = Path()
        for (i in 0..100) {
            val hz = 20.0 * 1000.0.pow(i / 100.0)
            val db = when {
                hz < 50 -> -12.0 * ((50.0 - hz) / 30.0)
                hz < 100 -> 2.5
                hz in 140.0..240.0 -> -2.0
                hz in 4500.0..6000.0 -> -1.5
                else -> 0.0
            }
            val waveDb = db + kotlin.math.sin(wavePhase + i * 0.22) * (if (hz < 100) 1.1 else 0.7)
            val x = (i / 100f) * w
            val y = dbY(waveDb, h)
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
        }
        canvas.drawPath(path, curvePaint)
        wavePhase += 0.12
        postInvalidateOnAnimation()
    }
}
