using System;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Windows.Forms;
using FileLens;

class ImagePreviewTests {
    static readonly BindingFlags Flags = BindingFlags.Instance | BindingFlags.NonPublic;
    static void Check(bool condition, string message) { if (!condition) throw new Exception(message); }
    static void DoubleClick(SelectablePictureBox picture, MouseButtons button, Point point) {
        typeof(Control).GetMethod("OnMouseDoubleClick", Flags).Invoke(picture, new object[] { new MouseEventArgs(button, 2, point.X, point.Y, 0) });
        Application.DoEvents();
    }
    static void Escape(Form window) {
        object[] args = new object[] { new Message(), Keys.Escape };
        Check((bool)typeof(ImagePreviewWindow).GetMethod("ProcessCmdKey", Flags).Invoke(window, args), "Escape handled");
        Application.DoEvents();
    }
    static void Wheel(SelectablePictureBox picture, Point anchor, int delta) {
        var e = new HandledMouseEventArgs(MouseButtons.None, 0, anchor.X, anchor.Y, delta);
        typeof(SelectablePictureBox).GetMethod("OnMouseWheel", Flags).Invoke(picture, new object[] { e });
        Check(e.Handled, "Zoom consumes wheel without scrolling twice"); Application.DoEvents();
    }
    static void Pointer(SelectablePictureBox picture, string method, Point screen) {
        Point point = picture.PointToClient(screen);
        typeof(SelectablePictureBox).GetMethod(method, Flags).Invoke(picture, new object[] { new MouseEventArgs(MouseButtons.Left, 1, point.X, point.Y, 0) });
    }
    [STAThread] static void Main() {
        Application.EnableVisualStyles();
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
        Directory.CreateDirectory(".impeccable/review");
        using (var main = new MainWindow(null)) {
            main.StartPosition = FormStartPosition.Manual; main.Location = new Point(-3000, -3000);
            main.Show(); Application.DoEvents();
            var picture = (SelectablePictureBox)typeof(MainWindow).GetField("picture", Flags).GetValue(main);
            Check((bool)typeof(Control).GetMethod("GetStyle", Flags).Invoke(picture, new object[] { ControlStyles.StandardDoubleClick }), "Picture supports native double-click events");
            DoubleClick(picture, MouseButtons.Left, Point.Empty);
            Check(main.OwnedForms.Length == 0, "No preview without an image");
            var source = new Bitmap(640, 400);
            using (var graphics = Graphics.FromImage(source)) {
                graphics.Clear(Color.White);
                graphics.FillRectangle(Brushes.Red, 10, 10, 24, 24);
                using (var font = new Font("Microsoft YaHei UI", 26)) graphics.DrawString("FileLens 图片预览", font, Brushes.Black, 110, 150);
            }
            picture.Image = source; picture.Parent.Visible = true; picture.Visible = true;
            ((Control)typeof(MainWindow).GetField("preview", Flags).GetValue(main)).Visible = false;
            picture.Bounds = new Rectangle(0, 0, 400, 400); Application.DoEvents();
            Point center = Point.Round(new PointF(picture.ImageBounds.Left + picture.ImageBounds.Width / 2, picture.ImageBounds.Top + picture.ImageBounds.Height / 2));
            DoubleClick(picture, MouseButtons.Right, center);
            DoubleClick(picture, MouseButtons.Left, Point.Empty);
            Check(main.OwnedForms.Length == 0, "Right-click and image letterbox do not open previews");
            DoubleClick(picture, MouseButtons.Left, center);
            Check(main.OwnedForms.Length == 1 && main.OwnedForms[0] is ImagePreviewWindow, "Double-click opens the owned, non-modal image window");
            var window = main.OwnedForms[0];
            var imageView = (SelectablePictureBox)typeof(ImagePreviewWindow).GetField("imageView", Flags).GetValue(window);
            var viewport = (Panel)imageView.Parent;
            Check(imageView.SizeMode == PictureBoxSizeMode.Zoom && !Object.ReferenceEquals(source, imageView.Image), "Preview fits independently owned pixels");
            Check(((Bitmap)imageView.Image).GetPixel(12, 12).ToArgb() == Color.Red.ToArgb(), "Original image color preserved");
            picture.Image = new Bitmap(20, 20); source.Dispose(); Application.DoEvents();
            Check(imageView.Image.Width == 640 && ((Bitmap)imageView.Image).GetPixel(12, 12).ToArgb() == Color.Red.ToArgb(), "Changing and disposing source cannot invalidate open preview");
            window.Size = new Size(760, 560); Application.DoEvents();
            Check(viewport.Width > 700 && imageView.Width > 650 && imageView.Height > 400, "Resizable window reserves space for image and copy controls");
            Check(!((Button)typeof(ImagePreviewWindow).GetField("copyText", Flags).GetValue(window)).Enabled, "Image without recognized text disables copy");
            Point anchor = new Point(viewport.ClientSize.Width / 2, viewport.ClientSize.Height / 2);
            double x = (double)(anchor.X - imageView.Left) / imageView.Width, y = (double)(anchor.Y - imageView.Top) / imageView.Height;
            int fittedWidth = imageView.Width;
            Wheel(imageView, imageView.PointToClient(viewport.PointToScreen(anchor)), 120);
            Check(imageView.Width > fittedWidth && viewport.AutoScrollMinSize == imageView.Size, "Wheel up enlarges scrollable image");
            Check(Math.Abs((anchor.X - imageView.Left) - x * imageView.Width) <= 2 && Math.Abs((anchor.Y - imageView.Top) - y * imageView.Height) <= 2, "Zoom preserves image coordinates under pointer");
            int enlargedWidth = imageView.Width;
            Wheel(imageView, imageView.PointToClient(viewport.PointToScreen(anchor)), -60);
            Check(imageView.Width < enlargedWidth && imageView.Width > fittedWidth, "High-resolution wheel supports fractional zoom");
            typeof(ImagePreviewWindow).GetMethod("ZoomImage", Flags).Invoke(window, new object[] { 3.0, anchor });
            viewport.AutoScrollPosition = new Point(100, 100);
            Point start = viewport.PointToScreen(new Point(200, 160));
            Pointer(imageView, "OnMouseDown", start);
            Pointer(imageView, "OnMouseMove", new Point(start.X - 60, start.Y - 40));
            Check(viewport.AutoScrollPosition == new Point(-160, -140), "Left drag moves enlarged image with stable coordinates");
            Pointer(imageView, "OnMouseUp", new Point(start.X - 60, start.Y - 40));
            Check(!imageView.Capture, "Release ends dragging");
            Point stopped = viewport.AutoScrollPosition;
            Pointer(imageView, "OnMouseMove", new Point(start.X - 90, start.Y - 90));
            Check(viewport.AutoScrollPosition == stopped, "Image stops moving after release");
            int zoomedWidth = imageView.Width;
            window.Size = new Size(900, 650); Application.DoEvents();
            Check(imageView.Width == zoomedWidth, "Manual zoom is preserved on resize");
            typeof(ImagePreviewWindow).GetMethod("ZoomImage", Flags).Invoke(window, new object[] { 1000.0, anchor });
            Check(imageView.Width == 640 * 16, "Zoom is bounded at 1600 percent");
            window.Size = new Size(760, 560); Application.DoEvents();
            DoubleClick(imageView, MouseButtons.Left, new Point(50, 50));
            Check(imageView.Width == fittedWidth && !viewport.HorizontalScroll.Visible && !viewport.VerticalScroll.Visible, "Double-click restores fit and removes scrollbars");
            window.Size = new Size(360, 280); Application.DoEvents();
            var hint = (Label)typeof(ImagePreviewWindow).GetField("hint", Flags).GetValue(window);
            Check(hint.Width == window.ClientSize.Width, "Footer fills compact window: hint=" + hint.Bounds + " client=" + window.ClientSize);
            Check(imageView.Width < fittedWidth && !viewport.HorizontalScroll.Visible && !viewport.VerticalScroll.Visible, "Fit follows minimum window size: image=" + imageView.Bounds + " viewport=" + viewport.ClientSize + " H=" + viewport.HorizontalScroll.Visible + " V=" + viewport.VerticalScroll.Visible);
            using (var compact = new Bitmap(window.Width, window.Height)) {
                window.DrawToBitmap(compact, new Rectangle(Point.Empty, window.Size));
                compact.Save(".impeccable/review/image-preview-compact.png");
            }
            window.Size = new Size(760, 560); Application.DoEvents();
            Wheel(imageView, imageView.PointToClient(viewport.PointToScreen(anchor)), 240);
            using (var capture = new Bitmap(window.Width, window.Height)) {
                window.DrawToBitmap(capture, new Rectangle(Point.Empty, window.Size));
                capture.Save(".impeccable/review/image-preview.png");
            }
            Image snapshot = imageView.Image;
            Escape(window);
            Check(window.IsDisposed && main.OwnedForms.Length == 0, "Escape closes and disposes preview");
            bool released = false;
            try { var width = snapshot.Width; } catch (ArgumentException) { released = true; }
            Check(released, "Closing preview releases its bitmap");
            Check(picture.Image.Width == 20, "Closing preview leaves the main image intact");
            picture.Focus();
            typeof(Control).GetMethod("OnKeyDown", Flags).Invoke(picture, new object[] { new KeyEventArgs(Keys.Enter) });
            Check(main.OwnedForms.Length == 1, "Enter opens preview for keyboard users");
            Application.DoEvents();
            window = main.OwnedForms[0];
            imageView = (SelectablePictureBox)typeof(ImagePreviewWindow).GetField("imageView", Flags).GetValue(window);
            int smallWidth = imageView.Width;
            Wheel(imageView, new Point(imageView.Width / 2, imageView.Height / 2), 120);
            Check(imageView.Width >= smallWidth && imageView.Width <= 20 * 16, "Wheel up never shrinks a tiny image at the zoom limit");
            typeof(MainWindow).GetMethod("ExitFromTray", Flags).Invoke(main, null); Application.DoEvents();
            Check(main.IsDisposed && window.IsDisposed, "Exiting from tray disposes the owned preview");
        }
        Console.WriteLine("PASS: image opening, anchored and fractional wheel zoom, bounded scale, drag/release, resize/fit, source lifetime, original colors, Escape and owner cleanup.");
    }
}
