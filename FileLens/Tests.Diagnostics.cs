using System;using System.Drawing;using System.Reflection;using System.Windows.Forms;using FileLens;
class DiagnosticsTests{
 static BindingFlags Flags=BindingFlags.Instance|BindingFlags.NonPublic;
 static object Field(MainWindow w,string name){return typeof(MainWindow).GetField(name,Flags).GetValue(w);}
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);}
 [STAThread] static int Main() {
  try {
   Control.CheckForIllegalCrossThreadCalls=true;
   Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
   Application.EnableVisualStyles();
   using(var w=new MainWindow(null)) {
    w.StartPosition=FormStartPosition.Manual; w.Location=new Point(-3000,-3000); w.Show();
    ((Button)w.Controls.Find("infoToggle",true)[0]).PerformClick();
    Application.DoEvents();
    var details=(RichTextBox)Field(w,"details");
    var button=(Button)Field(w,"copyDiagnostics");
    typeof(MainWindow).GetField("currentPath",Flags).SetValue(w,@"C:\Documents\中文 路径.pdf");
    details.Text="原因："+new string('错',1000)+"\r\n完整路径和错误末尾";
    string error=details.Text;
    Check(details.Visible&&details.Focus(),"Opening document information makes diagnostics focusable");
    details.SelectAll();
    Check(details.ReadOnly&&details.ShortcutsEnabled,"Diagnostics are read-only with copy shortcuts");
    Check(details.SelectedText==error,"Long error can be selected without truncation");
    Check(button.Enabled&&button.Visible,"Diagnostic copy button is available");
    var diagnosticText=typeof(MainWindow).GetMethod("DiagnosticText",Flags);
    string report=(string)diagnosticText.Invoke(w,null);
    Check(report.Contains(error)&&report.Contains("中文 路径.pdf"),"One-click report keeps full path and complete error");
    w.Width=760; Application.DoEvents();
    Check(button.Visible&&button.Right<=button.Parent.ClientSize.Width,"Copy entry stays available in a narrow window");
    var banner=(Label)Field(w,"cacheBanner");
    banner.Text="缓存时间：2026-10-29"; banner.Visible=true;
    report=(string)diagnosticText.Invoke(w,null);
    Check(report.Contains(banner.Text),"Report includes cache state");
   }
   Console.WriteLine("PASS: selectable read-only diagnostics, full error/path report, copy entry in narrow window, cache status.");
   return 0;
  } catch(Exception e) { Console.Error.WriteLine(e); return 1; }
 }
}
