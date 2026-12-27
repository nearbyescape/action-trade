package com.actiontrade.app

import android.content.ContentProvider
import android.content.ContentValues
import android.database.MatrixCursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import java.io.File

/** Lets another app read the signal list the user chose to share. It serves that one file only. */
class ShareProvider : ContentProvider() {
    companion object { const val FILE = "signals.csv" }
    private val file get() = File(context!!.cacheDir, FILE)
    override fun onCreate() = true
    override fun getType(uri: Uri) = "text/csv"
    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
    override fun query(uri: Uri, p: Array<String>?, s: String?, a: Array<String>?, o: String?) = MatrixCursor(arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE)).apply { addRow(arrayOf<Any>(FILE, file.length())) }
    override fun insert(uri: Uri, v: ContentValues?): Uri? = null
    override fun delete(uri: Uri, s: String?, a: Array<String>?) = 0
    override fun update(uri: Uri, v: ContentValues?, s: String?, a: Array<String>?) = 0
}
