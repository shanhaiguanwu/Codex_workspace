using System;
using System.Drawing;
using System.Reflection;
using System.Windows.Forms;
using FileLens;
class UIReview {
    static void Check(bool ok, string message) { if (!ok) throw new Exception(message); }
    static void WaitFor(Func<bool> condition) {
        var timeout = System.Diagnostics.Stopwatch.StartNew();
        while (!condition() && timeout.ElapsedMilliseconds < 70000) { Application.DoEvents(); System.Threading.Thread.Sleep(20); }
        Check(condition(), "Worker UI result timed out");
    }
    static void DragOnPage(PictureBox control, int first, int last) {
        var picture=(SelectablePictureBox)control;
        RectangleF a=picture.ScreenBox(picture.TextLayer[first]), b=picture.ScreenBox(picture.TextLayer[last]);
        var start=Point.Round(new PointF(a.Left+a.Width/2,a.Top+a.Height/2));
        var end=Point.Round(new PointF(b.Left+b.Width/2,b.Top+b.Height/2));
        foreach(string name in new string[]{"OnMouseDown","OnMouseMove","OnMouseUp"}) {
            Point point=name=="OnMouseDown" ? start : end;
            typeof(SelectablePictureBox).GetMethod(name,BindingFlags.Instance|BindingFlags.NonPublic).Invoke(picture,new object[]{new MouseEventArgs(MouseButtons.Left,1,point.X,point.Y,0)});
        }
    }
    [STAThread] static void Run() {
        Application.EnableVisualStyles();
        using (var chart = new ByteChart()) {
            chart.SetData(new byte[] { 0, 31, 32, 255 });
            int[] bins = (int[])typeof(ByteChart).GetField("bins", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(chart);
            Check(bins[0] == 2 && bins[1] == 1 && bins[7] == 1, "Byte distribution boundaries");
            chart.SetData(new byte[0]);
            Check(Array.TrueForAll(bins, delegate(int n) { return n == 0; }), "Chart resets");
        }
        using (var sheet = new ReadingSheet()) {
            var getStyle = typeof(Control).GetMethod("GetStyle", BindingFlags.Instance | BindingFlags.NonPublic);
            Check((bool)getStyle.Invoke(sheet, new object[] { ControlStyles.ResizeRedraw }), "Border must repaint completely on resize");
            Check((bool)getStyle.Invoke(sheet, new object[] { ControlStyles.OptimizedDoubleBuffer }), "Border uses double buffering");
        }
        using (var window = new MainWindow(null)) {
            window.StartPosition = FormStartPosition.Manual; window.Location = new Point(-3000, -3000);
            window.Show(); Application.DoEvents();
            var method = typeof(MainWindow).GetMethod("LoadFile", BindingFlags.Instance | BindingFlags.NonPublic);
            method.Invoke(window, new object[] { "README.md" });
            var title = (Label)typeof(MainWindow).GetField("documentTitle", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
            Check(title.Text == "README.md", "Document title");
            var preview = (RichTextBox)typeof(MainWindow).GetField("preview", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
            Check(preview.Text.Contains("FileLens"), "Text preview");
            var contentToCopy = typeof(MainWindow).GetMethod("ContentToCopy", BindingFlags.Instance | BindingFlags.NonPublic);
            preview.Select(0, 8);
            Check((string)contentToCopy.Invoke(window, null) == preview.SelectedText, "Copy selected source text");
            preview.Select(0, 0);
            for (int i = 0; i < 12; i++) {
                window.Size = new Size(i % 2 == 0 ? 1465 : 800, i % 2 == 0 ? 1020 : 600);
                Application.DoEvents();
            }
            window.Size = new Size(1180, 800); Application.DoEvents();
            using (var image = new Bitmap(window.Width, window.Height)) { window.DrawToBitmap(image, new Rectangle(0, 0, window.Width, window.Height)); image.Save("Assets/ui-resize.png"); }
            window.Width = 800; Application.DoEvents();
            var info = (Panel)typeof(MainWindow).GetField("inspector", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
            Check(!info.Visible && preview.Width > 300, "Compact reading layout");
            window.Size = new Size(1180, 800);
            var picture = (PictureBox)typeof(MainWindow).GetField("picture", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
            var select = (Button)typeof(MainWindow).GetField("selectText", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
            var copyImage = (Button)typeof(MainWindow).GetField("copyImage", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
            var copy = (Button)typeof(MainWindow).GetField("copyContent", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
            var meta = (Label)typeof(MainWindow).GetField("documentMeta", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
            foreach (string office in new string[] { "layout.docx", "layout.doc", "workbook.xlsx", "workbook.xls", "slides.pptx", "slides.ppt" }) {
                method.Invoke(window, new object[] { "Assets/test-fixtures/office/" + office });
                WaitFor(delegate { return picture.Visible && picture.Image != null && meta.Text.Contains("Office 内容预览") && select.Enabled && copy.Enabled; });
                Check(picture.Visible&&!preview.Visible,"Office defaults to original continuous layout");
                Check(!preview.Visible, "Original layout remains available: " + office);
                var layer=(SelectablePictureBox)picture;
                Check(layer.TextLayer.Count>5,"Office has native character boxes");
                DragOnPage(picture,0,4);
                Check(layer.HasSelection && picture.Visible && !preview.Visible,"Native page drag stays in original layout");
                Check((string)contentToCopy.Invoke(window,null)==layer.SelectedText && copy.Text=="复制选中","Native drag copies only selection");
                using(var image=new Bitmap(window.Width,window.Height)){window.DrawToBitmap(image,new Rectangle(0,0,window.Width,window.Height));image.Save("Assets/ui-drag-native.png");}
                layer.ClearSelection();
                using (var image = new Bitmap(window.Width, window.Height)) { window.DrawToBitmap(image, new Rectangle(0, 0, window.Width, window.Height)); image.Save("Assets/ui-office-" + System.IO.Path.GetExtension(office).TrimStart('.') + ".png"); }
                string text = (string)contentToCopy.Invoke(window, null);
                Check(!String.IsNullOrWhiteSpace(text) && !text.StartsWith("00000000"), "Copies actual Office page text: " + office);
                select.PerformClick();
                Check(preview.Visible && !picture.Visible && !String.IsNullOrWhiteSpace(preview.Text), "Selectable Office text: " + office);
                preview.Select(0, Math.Min(5, preview.TextLength));
                Check((string)contentToCopy.Invoke(window, null) == preview.SelectedText, "Copies Office selection: " + office);
                select.PerformClick();
                Check(picture.Visible && !preview.Visible, "Returns to original layout: " + office);
                Console.WriteLine("Window preview and copy text passed: " + office);
            }
            method.Invoke(window, new object[] { "Assets/test-fixtures/sample.png" });
            WaitFor(delegate { return picture.Visible && picture.Image != null; });
            Check(!preview.Visible, "Image replaces Office preview");
            Check(!copy.Enabled && copyImage.Enabled && !select.Enabled, "Image copies as image without stale Office text");
            Check(String.IsNullOrEmpty((string)contentToCopy.Invoke(window, null)), "No stale Office text after image switch");
            method.Invoke(window, new object[] { "Assets/test-fixtures/two-pages.pdf" });
            var navigation = (Panel)typeof(MainWindow).GetField("navigation", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
            WaitFor(delegate { return picture.Visible && navigation.Visible; });
            var next = (Button)typeof(MainWindow).GetField("next", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
            Check(next.Enabled, "PDF second page available");
            Check(!copy.Enabled && copyImage.Enabled && !select.Enabled, "Blank PDF offers image copy without fake text");
            next.PerformClick();
            var currentPage = typeof(MainWindow).GetField("currentPage", BindingFlags.Instance | BindingFlags.NonPublic);
            WaitFor(delegate { return (int)currentPage.GetValue(window) == 1 && !next.Enabled; });
            Check(!next.Enabled, "PDF last page disables next");
            method.Invoke(window, new object[] { "Assets/test-fixtures/ocr/中文图片.png" });
            WaitFor(delegate { return picture.Visible && select.Enabled && copy.Enabled && meta.Text.Contains("OCR"); });
            Check(((string)contentToCopy.Invoke(window, null)).Contains("中文内容可以选择复制"), "Image OCR text available for copy");
            Check(copy.Text == "复制图片文字" && copyImage.Enabled, "Image supports both text and image copy");
            Check(picture.Visible&&!preview.Visible,"OCR image opens in original layout by default");
            DragOnPage(picture,1,3);
            Check(picture.Visible && !preview.Visible && (string)contentToCopy.Invoke(window,null)=="片文字","Image supports partial drag on original pixels");
            using(var image=new Bitmap(window.Width,window.Height)){window.DrawToBitmap(image,new Rectangle(0,0,window.Width,window.Height));image.Save("Assets/ui-drag-image.png");}
            var imageLayer=(SelectablePictureBox)picture;
            int english=-1;
            for(int i=0;i<imageLayer.TextLayer.Count;i++) if(imageLayer.TextLayer[i].Line==2) {english=i;break;}
            Check(english>=0,"English OCR character coordinates");
            int englishLast=english;
            for(int i=english;i<imageLayer.TextLayer.Count && imageLayer.TextLayer[i].Line==2;i++) {if(imageLayer.TextLayer[i].Text=="R") {englishLast=i;break;}}
            DragOnPage(picture,english,englishLast);
            Check((string)contentToCopy.Invoke(window,null)=="FileLens OCR","English partial drag preserves spaces: " + (string)contentToCopy.Invoke(window,null));
            DragOnPage(picture,englishLast,english);
            Check((string)contentToCopy.Invoke(window,null)=="FileLens OCR","Reverse English drag");
            window.Size=new Size(1440,950);Application.DoEvents();
            DragOnPage(picture,1,3);
            Check((string)contentToCopy.Invoke(window,null)=="片文字","Original image drag remains aligned after resize");
            window.Size=new Size(1180,800);Application.DoEvents();
            imageLayer.ClearSelection();
            select.PerformClick();
            Check(preview.Visible && preview.Text.Contains("12345"), "Image OCR selection view");
            preview.Select(0, Math.Min(5, preview.TextLength));
            Check((string)contentToCopy.Invoke(window, null) == preview.SelectedText, "Image OCR selection copy");
            method.Invoke(window, new object[] { "Assets/test-fixtures/ocr/扫描文件.pdf" });
            WaitFor(delegate { return picture.Visible && navigation.Visible && select.Enabled && copy.Enabled && meta.Text.Contains("OCR"); });
            Check(((string)contentToCopy.Invoke(window, null)).Contains("12345"), "Scanned PDF first page copy");
            DragOnPage(picture,1,3);
            next.PerformClick();
            Check(!((SelectablePictureBox)picture).HasSelection,"Page change immediately clears drag selection");
            WaitFor(delegate { return (int)currentPage.GetValue(window) == 1 && copy.Enabled && ((string)contentToCopy.Invoke(window, null)).Contains("67890"); });
            Check(!((string)contentToCopy.Invoke(window, null)).Contains("12345"), "Scanned PDF clears previous page OCR");
            DragOnPage(picture,2,4);
            Check(picture.Visible && !preview.Visible && (string)contentToCopy.Invoke(window,null)=="文件第","Scanned PDF supports original-page partial selection");
            using(var image=new Bitmap(window.Width,window.Height)){window.DrawToBitmap(image,new Rectangle(0,0,window.Width,window.Height));image.Save("Assets/ui-drag-pdf.png");}
            ((SelectablePictureBox)picture).ClearSelection();
            select.PerformClick();
            Check(preview.Visible && preview.Text.Contains("67890"), "Scanned PDF selected text view");
            method.Invoke(window, new object[] { "Assets/test-fixtures/ocr/blank.png" });
            WaitFor(delegate { return picture.Visible && meta.Text.Contains("OCR"); });
            Check(!select.Enabled && !copy.Enabled && copyImage.Enabled, "Blank image clears stale OCR copy state");
            window.Close();
        }
        Console.WriteLine("UI checks passed: chart boundaries/reset, document loading, compact layout, border redraw, repeated resizing, six Office format integration, image switch, PDF paging, Chinese/English image OCR, scanned PDF OCR selection and page copy, original-page drag selection.");
    }
[STAThread] static int Main(){try{Control.CheckForIllegalCrossThreadCalls=true;Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);Run();return 0;}catch(Exception e){Console.Error.WriteLine(e);return 1;}}
}
