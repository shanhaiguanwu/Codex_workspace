# Dart JNI resolves these Kotlin coroutine/result types and members by exact name.
-keep interface kotlin.coroutines.Continuation { *; }
-keep class kotlin.coroutines.** { *; }
-keep class kotlin.Result** { *; }
-keep class kotlin.Unit { *; }
-keep class kotlin.jvm.internal.DefaultConstructorMarker { *; }
-keep class com.github.dart_lang.jni.** { *; }
-keep class io.flutter.plugins.sharedpreferences.** { *; }
