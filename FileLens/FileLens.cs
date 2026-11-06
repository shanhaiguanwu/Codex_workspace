using System;
using System.IO;
using System.Text;
using System.Drawing;
using System.Windows.Forms;
using System.Diagnostics;
using System.Threading.Tasks;
using System.Collections.Generic;
using System.Web.Script.Serialization;

namespace FileLens {
    public class Detection {
        public string Name, Mime;
        public bool Text;
        public Detection(string name, string mime, bool text) { Name = name; Mime = mime; Text = text; }
    }
    public static class Detector {
        static bool Starts(byte[] b, params byte[] prefix) {
            if (b.Length < prefix.Length) return false;
            for (int i = 0; i < prefix.Length; i++) if (b[i] != prefix[i]) return false;
            return true;
        }
        public static Detection Identify(byte[] b, bool complete) {
            if (b.Length == 0) return new Detection("空文件", "application/x-empty", false);
            if (Starts(b, 0x25,0x50,0x44,0x46,0x2d)) return new Detection("PDF", "application/pdf", false);
            if (Starts(b, 0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a)) return new Detection("PNG", "image/png", false);
            if (Starts(b, 0xff,0xd8,0xff)) return new Detection("JPEG", "image/jpeg", false);
            if (Starts(b, 0x47,0x49,0x46,0x38) && b.Length >= 6 && (b[4] == 0x37 || b[4] == 0x39) && b[5] == 0x61) return new Detection("GIF", "image/gif", false);
            if (b.Length >= 12 && Starts(b,0x52,0x49,0x46,0x46) && b[8]==0x57 && b[9]==0x45 && b[10]==0x42 && b[11]==0x50) return new Detection("WebP", "image/webp", false);
            if (Starts(b,0x50,0x4b,0x03,0x04) || Starts(b,0x50,0x4b,0x05,0x06) || Starts(b,0x50,0x4b,0x07,0x08)) return new Detection("ZIP 容器", "application/zip", false);
            try {
                if (Array.IndexOf(b,(byte)0) >= 0) throw new DecoderFallbackException();
                // shortcut: a truncated sample may end mid-character; defer text identification until streaming validation is added.
                string s = new UTF8Encoding(false,true).GetString(b);
                foreach (char c in s) if (char.IsControl(c) && c != '\r' && c != '\n' && c != '\t' && c != '\f') throw new DecoderFallbackException();
                if (complete) return new Detection("UTF-8 文本", "text/plain", true);
            } catch (DecoderFallbackException) {}
            return new Detection("未知二进制", "application/octet-stream", false);
        }
        public static string MatchExtensions(object value, string ext) {
            var extensions = value as System.Collections.IEnumerable;
            if (String.IsNullOrEmpty(ext) || extensions == null || value is string) return "无法比较";
            string compare = "无法比较";
            foreach (var item in extensions) {
                compare = "不一致";
                if (String.Equals(Convert.ToString(item).TrimStart('.'), ext.TrimStart('.'), StringComparison.OrdinalIgnoreCase)) return "一致";
            }
            return compare;
        }
        public static string Match(Detection d, string ext) {
            ext = ext.ToLowerInvariant();
            if (ext.Length == 0 || d.Name == "未知二进制" || d.Name == "空文件" || d.Name == "ZIP 容器" || d.Text) return "无法比较";
            bool yes = (d.Name == "PDF" && ext == ".pdf") || (d.Name == "PNG" && ext == ".png") ||
                (d.Name == "JPEG" && (ext == ".jpg" || ext == ".jpeg")) ||
                (d.Name == "GIF" && ext == ".gif") || (d.Name == "WebP" && ext == ".webp");
            return yes ? "一致" : "不一致";
        }
    }
    static class Program {
        [STAThread] static void Main(string[] args) {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            var window=new MainWindow(args.Length==1?args[0]:null) { StartPosition=FormStartPosition.CenterScreen, WindowState=FormWindowState.Maximized };
            Application.Run(window);
        }
    }
    public class ByteChart : Control {
        readonly int[] bins = new int[8];
        int sampleSize;
        public ByteChart() { DoubleBuffered = true; BackColor = Color.White; AccessibleName = "文件字节分布图"; }
        public void SetData(byte[] data) {
            Array.Clear(bins, 0, bins.Length); sampleSize = data.Length;
            foreach (byte b in data) bins[b / 32]++;
            AccessibleDescription = sampleSize == 0 ? "无采样数据" : "采样 " + sampleSize + " 字节，按字节值分为八组";
            Invalidate();
        }
        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            var g = e.Graphics; g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            using (var font = new Font("Microsoft YaHei UI", 9))
            using (var small = new Font("Microsoft YaHei UI", 7))
            using (var ink = new SolidBrush(Color.Black))
            using (var muted = new SolidBrush(Color.Black))
            using (var bar = new SolidBrush(Color.Black))
            using (var line = new Pen(Color.Black)) {
                g.DrawString("内容分布", font, ink, 0, 4);
                g.DrawString("按字节值分组 · 占采样比例", small, muted, 0, 30);
                float left = 30, top = 65, bottom = 153, step = Math.Max(10, (Width - 40) / 8f);
                for (int tick = 0; tick <= 2; tick++) {
                    float y = bottom - tick * (bottom - top) / 2;
                    g.DrawLine(line, left, y, Width - 5, y);
                    g.DrawString((tick * 50) + "%", small, muted, 0, y - 7);
                }
                for (int i = 0; i < bins.Length; i++) {
                    float h = sampleSize == 0 ? 0 : (bottom - top) * bins[i] / sampleSize;
                    g.FillRectangle(bar, left + i * step + 3, bottom - h, Math.Max(2, step - 7), h);
                }
                g.DrawString("00", small, muted, left, 161);
                g.DrawString("字节值", small, muted, Width / 2 - 15, 161);
                g.DrawString("FF", small, muted, Width - 22, 161);
                if (sampleSize == 0) g.DrawString("打开文件后生成", small, muted, left + 18, 104);
                g.DrawString("采样上限 5 MiB + 1 字节", small, muted, 0, 187);
            }
        }
    }
    public class MonochromeButton : Button {
        protected override void OnMouseEnter(EventArgs e) { base.OnMouseEnter(e); Invalidate(); }
        protected override void OnMouseLeave(EventArgs e) { base.OnMouseLeave(e); Invalidate(); }
        protected override void OnPaint(PaintEventArgs e) {
            bool hover = Enabled && ClientRectangle.Contains(PointToClient(Cursor.Position));
            bool dark = Enabled && (BackColor == Color.Black || hover);
            Color foreground = dark ? Color.White : Color.Black;
            e.Graphics.Clear(dark ? Color.Black : Color.White);
            if (FlatAppearance.BorderSize > 0 || !Enabled) {
                using (var pen = new Pen(foreground)) {
                    if (!Enabled) pen.DashStyle = System.Drawing.Drawing2D.DashStyle.Dot;
                    e.Graphics.DrawRectangle(pen, 0, 0, Width - 1, Height - 1);
                }
            }
            var flags = TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix;
            flags |= TextAlign == ContentAlignment.MiddleLeft ? TextFormatFlags.Left : TextFormatFlags.HorizontalCenter;
            TextRenderer.DrawText(e.Graphics, Text, Font, new Rectangle(8, 0, Math.Max(0, Width - 16), Height), foreground, flags);
            if (Focused && ShowFocusCues) ControlPaint.DrawFocusRectangle(e.Graphics, new Rectangle(4, 4, Width - 8, Height - 8), foreground, dark ? Color.Black : Color.White);
        }
    }
    public class ReadingSheet : Panel {
        public ReadingSheet() {
            // Repaint the old border area as well as newly exposed pixels on resize.
            SetStyle(ControlStyles.ResizeRedraw | ControlStyles.OptimizedDoubleBuffer | ControlStyles.AllPaintingInWmPaint, true);
        }
        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            if (ClientSize.Width > 0 && ClientSize.Height > 0)
                e.Graphics.DrawLine(Pens.Black, 0, 0, ClientSize.Width - 1, 0);
        }
    }
    public class PageViewport : Panel {
        class PageView {public Bitmap Image;public Dictionary<string,object> Result;}
        readonly Dictionary<int,PageView> pages=new Dictionary<int,PageView>();
        readonly Dictionary<int,Size> sizes=new Dictionary<int,Size>();
        readonly Dictionary<int,string> failures=new Dictionary<int,string>();
        int[] tops=new int[0],heights=new int[0];
        double zoom=1,anchorFraction;
        int anchorPage;
        bool updatingLayout;
        public int DocumentPages {get;private set;}
        public int ViewPage {get;private set;}
        public int ActivePage {get;set;}
        public Size ReferenceSize {get;private set;}
        public int MaxPageWidth {get {int width=ReferenceSize.Width;foreach(var size in sizes.Values)width=Math.Max(width,size.Width);return width;}}
        public bool Continuous {get{return DocumentPages>1;}}
        public event MouseEventHandler ReadingWheel;
        public event Action<int> PageInView;
        public PageViewport(){DoubleBuffered=true;}
        public void ClearPageData(){foreach(var page in pages.Values)page.Image.Dispose();pages.Clear();failures.Clear();Invalidate();}
        public void SetPageError(int page,string message){failures[page]=message;Invalidate();}
        public void ResetDocument(){ClearPageData();sizes.Clear();DocumentPages=0;anchorPage=0;anchorFraction=0;tops=heights=new int[0];BackColor=Color.White;Invalidate();}
        public bool Configure(int count,Size reference){if(DocumentPages==count&&Continuous)return false;ResetDocument();DocumentPages=count;ReferenceSize=reference;return true;}
        public void StorePage(int index,Dictionary<string,object> result,Image image){
            if(index<0||index>=DocumentPages)return;
            PageView old;if(pages.TryGetValue(index,out old)&&Object.ReferenceEquals(old.Result,result))return;
            int anchor=anchorPage;int offset=heights.Length>anchor?(int)Math.Round(anchorFraction*heights[anchor]):0;
            failures.Remove(index);if(old!=null)old.Image.Dispose();pages[index]=new PageView{Image=new Bitmap(image),Result=result};sizes[index]=image.Size;
            updatingLayout=true;Rebuild(zoom);if(tops.Length>anchor)AutoScrollPosition=new Point(-AutoScrollPosition.X,Math.Max(0,tops[anchor]+Math.Min(offset,heights[anchor]-1)));
            updatingLayout=false;CaptureAnchor();Invalidate();
        }
        void CaptureAnchor(){if(!Continuous||tops.Length==0)return;anchorPage=PageAt(-AutoScrollPosition.Y);anchorFraction=(double)(-AutoScrollPosition.Y-tops[anchorPage])/Math.Max(1,heights[anchorPage]);}
        public void TrimPages(){var remove=new List<int>();foreach(int index in pages.Keys)if(Math.Abs(index-ViewPage)>1&&index!=ActivePage)remove.Add(index);foreach(int index in remove){pages[index].Image.Dispose();pages.Remove(index);}}
        public int PageAt(int y){if(tops.Length==0)return 0;int low=0,high=DocumentPages-1;while(low<high){int mid=(low+high+1)/2;if(tops[mid]<=y)low=mid;else high=mid-1;}return low;}
        public Rectangle PageBounds(int page){if(page<0||page>=DocumentPages||tops.Length==0)return Rectangle.Empty;Size size;sizes.TryGetValue(page,out size);if(size.IsEmpty)size=ReferenceSize;int width=Math.Max(1,(int)Math.Round(size.Width*zoom));int content=Math.Max(ClientSize.Width,AutoScrollMinSize.Width);return new Rectangle((content-width)/2+AutoScrollPosition.X,tops[page]+AutoScrollPosition.Y,width,heights[page]);}
        void Rebuild(double scale){
            if(!Continuous)return;zoom=scale;tops=new int[DocumentPages];heights=new int[DocumentPages];long top=12;
            for(int index=0;index<DocumentPages;index++){Size size;if(!sizes.TryGetValue(index,out size))size=ReferenceSize;tops[index]=(int)Math.Min(Int32.MaxValue-10000,top);heights[index]=Math.Max(1,(int)Math.Round(size.Height*scale));top+=heights[index]+18;}
            top+=Math.Max(0,ClientSize.Height-heights[DocumentPages-1]-18)+64;
            AutoScrollMinSize=new Size(Math.Max(1,(int)Math.Round(MaxPageWidth*scale))+24,(int)Math.Min(Int32.MaxValue-10000,top));
        }
        public void LayoutPages(double scale,Control active){
            int anchor=anchorPage;double fraction=anchorFraction;
            updatingLayout=true;Rebuild(scale);AutoScrollPosition=new Point(-AutoScrollPosition.X,Math.Max(0,tops[anchor]+(int)(fraction*heights[anchor])));PositionActive(active);PerformLayout();updatingLayout=false;Invalidate();
        }
        public void PositionActive(Control active){if(Continuous)active.Bounds=PageBounds(ActivePage);}
        public void ScrollToPage(int page,Control active){if(!Continuous)return;AutoScrollPosition=new Point(-AutoScrollPosition.X,tops[page]);ViewPage=page;CaptureAnchor();PositionActive(active);Invalidate();}
        public void Moved(Control active){if(!Continuous)return;CaptureAnchor();PositionActive(active);int page=PageAt(-AutoScrollPosition.Y+1);if(page!=ViewPage||page!=ActivePage){ViewPage=page;if(PageInView!=null)PageInView(page);}TrimPages();Invalidate();}
        protected override Point ScrollToControl(Control activeControl){return Continuous?DisplayRectangle.Location:base.ScrollToControl(activeControl);}
        protected override void OnScroll(ScrollEventArgs e){base.OnScroll(e);if(Continuous&&!updatingLayout){CaptureAnchor();Invalidate();int page=PageAt(-AutoScrollPosition.Y+1);if(page!=ViewPage){ViewPage=page;if(PageInView!=null)PageInView(page);}}}
        protected override void OnMouseWheel(MouseEventArgs e){if(ReadingWheel==null){base.OnMouseWheel(e);return;}var handled=e as HandledMouseEventArgs;if(handled!=null)handled.Handled=true;ReadingWheel(this,e);}
        protected override void OnPaint(PaintEventArgs e){base.OnPaint(e);if(!Continuous)return;int first=Math.Max(0,PageAt(-AutoScrollPosition.Y)-1);for(int index=first;index<DocumentPages;index++){Rectangle rect=PageBounds(index);if(rect.Top>ClientSize.Height)break;if(rect.Bottom<0)continue;e.Graphics.FillRectangle(Brushes.White,rect);PageView page;if(index!=ActivePage&&pages.TryGetValue(index,out page))e.Graphics.DrawImage(page.Image,rect);else if(index!=ActivePage)TextRenderer.DrawText(e.Graphics,"第 "+(index+1)+" 页 · "+(failures.ContainsKey(index)?failures[index]:"正在加载…"),Font,rect,Color.Black,TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter);e.Graphics.DrawRectangle(Pens.Black,rect.X-1,rect.Y-1,rect.Width+1,rect.Height+1);}}
        protected override void Dispose(bool disposing){if(disposing)ResetDocument();base.Dispose(disposing);}
    }
    public class PageTextSpan {
        public string Text, Before;
        public int Line;
        public RectangleF Box, Cell;
    }
    public class SelectablePictureBox : PictureBox {
        readonly List<PageTextSpan> spans = new List<PageTextSpan>();
        readonly List<List<int>> visualRows = new List<List<int>>();
        List<int> pointerSelection;
        int[] spanRows = new int[0];
        int anchor = -1, head = -1;
        bool dragging, panning, panKey;
        bool panMode;
        Point dragStart, panStart, panScroll;
        MouseButtons panButton;
        public bool PanMode { get { return panMode; } set { panMode=value; Cursor=value||panKey ? Cursors.SizeAll : Cursors.Default; } }
        public void SetPanKey(bool pressed) { panKey=pressed; if(!panning)Cursor=panMode||panKey ? Cursors.SizeAll : Cursors.Default; }
        public void CancelPan() { panning=false; dragging=false; panKey=false; Capture=false; Cursor=panMode ? Cursors.SizeAll : Cursors.Default; }
        public void BeginPointer(MouseEventArgs e){OnMouseDown(e);}
        public event EventHandler SelectionChanged;
        public event MouseEventHandler ZoomWheel;
        protected override void OnMouseWheel(MouseEventArgs e) {
            if ((ModifierKeys & Keys.Control) != 0) {
                var handled=e as HandledMouseEventArgs;if(handled!=null)handled.Handled=true;
                if (ZoomWheel != null) ZoomWheel(this, e);
                return;
            }
            base.OnMouseWheel(e);
        }
        public IList<PageTextSpan> TextLayer { get { return spans.AsReadOnly(); } }
        public bool HasSelection { get { return anchor >= 0 && head >= 0; } }
        public SelectablePictureBox() {
            SetStyle(ControlStyles.Selectable | ControlStyles.ResizeRedraw | ControlStyles.OptimizedDoubleBuffer, true);
            TabStop = true;
            AccessibleName = "原页面，可选文字；滚轮阅读及翻页，Ctrl 加滚轮缩放；中键或空格加左键拖动页面";
        }
        public RectangleF ImageBounds {
            get {
                if (Image == null || ClientSize.Width <= 0 || ClientSize.Height <= 0) return RectangleF.Empty;
                float ratio = Math.Min((float)ClientSize.Width / Image.Width, (float)ClientSize.Height / Image.Height);
                int width = (int)(Image.Width * ratio), height = (int)(Image.Height * ratio);
                return new RectangleF((ClientSize.Width-width)/2, (ClientSize.Height-height)/2, width, height);
            }
        }
        public RectangleF ScreenBox(PageTextSpan span) {
            return ScreenBox(span.Box, ImageBounds);
        }
        static RectangleF ScreenBox(RectangleF box, RectangleF image) {
            return new RectangleF(image.Left+box.X*image.Width, image.Top+box.Y*image.Height,
                                  box.Width*image.Width, box.Height*image.Height);
        }
        public string SearchableText {
            get { var text=new StringBuilder(); for(int i=0;i<spans.Count;i++){if(i>0)text.Append(spans[i].Line!=spans[i-1].Line ? "\r\n" : spans[i].Before);text.Append(spans[i].Text);}return text.ToString(); }
        }
        public RectangleF SelectionBounds {
            get { RectangleF result=RectangleF.Empty;foreach(int i in SelectedIndices())result=result.IsEmpty?ScreenBox(spans[i]):RectangleF.Union(result,ScreenBox(spans[i]));return result; }
        }
        IEnumerable<int> SelectedIndices() {
            if(!HasSelection)yield break;
            if(pointerSelection!=null) { foreach(int i in pointerSelection)yield return i; }
            else for(int i=Math.Min(anchor,head);i<=Math.Max(anchor,head);i++)yield return i;
        }
        public bool SelectTextRange(int start,int length) {
            if(start<0||length<=0)return false;
            int offset=0,first=-1,last=-1;
            for(int i=0;i<spans.Count;i++) {
                if(i>0)offset+=(spans[i].Line!=spans[i-1].Line ? "\r\n" : spans[i].Before ?? "").Length;
                if(offset<start+length && offset+spans[i].Text.Length>start){if(first<0)first=i;last=i;}
                offset+=spans[i].Text.Length;
            }
            if(first<0)return false;CancelPan();pointerSelection=null;anchor=first;head=last;Changed();return true;
        }
        public string SelectedText {
            get {
                if (!HasSelection) return "";
                var text = new StringBuilder();
                int previous=-1;
                foreach(int i in SelectedIndices()) {
                    if(previous>=0) {
                        if(pointerSelection==null)text.Append(spans[i].Line!=spans[previous].Line ? "\r\n" : spans[i].Before);
                        else text.Append(spanRows[i]!=spanRows[previous] ? "\r\n" : SeparateColumns(previous,i) ? "\t" : spans[i].Before);
                    }
                    text.Append(spans[i].Text);
                    previous=i;
                }
                return text.ToString();
            }
        }
        void Changed() { Invalidate(); if (SelectionChanged != null) SelectionChanged(this, EventArgs.Empty); }
        public void ClearSelection() { anchor = head = -1; pointerSelection=null; CancelPan(); Changed(); }
        public void SelectAllText() { if (spans.Count > 0) { pointerSelection=null; anchor=0; head=spans.Count-1; Changed(); } }
        public void SetTextLayer(object data) {
            ClearSelection(); spans.Clear();
            var rows = data as System.Collections.IEnumerable;
            if (rows != null) foreach (object row in rows) {
                if (spans.Count >= 20000) break;
                var item = row as Dictionary<string,object>;
                if (item == null || !item.ContainsKey("box") || !item.ContainsKey("text") || !item.ContainsKey("line")) continue;
                try {
                    RectangleF bounds=ReadTextBox(item["box"]);
                    string text=Convert.ToString(item["text"]);
                    if (bounds.Width<=0 || bounds.Height<=0 || String.IsNullOrEmpty(text)) continue;
                    int line=Convert.ToInt32(item["line"]);
                    if (line<0) continue;
                    object cell;
                    item.TryGetValue("cell",out cell);
                    spans.Add(new PageTextSpan { Text=text, Before=item.ContainsKey("before") ? Convert.ToString(item["before"]) : "",
                                                Line=line, Box=bounds, Cell=ReadTextBox(cell) });
                } catch (FormatException) {} catch (InvalidCastException) {} catch (OverflowException) {}
            }
            BuildVisualRows();
            Invalidate();
        }
        static RectangleF ReadTextBox(object data) {
            var box=data as System.Collections.IList;
            if(box==null || box.Count!=4)return RectangleF.Empty;
            try {
                float x=Convert.ToSingle(box[0]), y=Convert.ToSingle(box[1]), w=Convert.ToSingle(box[2]), h=Convert.ToSingle(box[3]);
                if(Single.IsNaN(x+y+w+h) || Single.IsInfinity(x+y+w+h) || w<=0 || h<=0)return RectangleF.Empty;
                return RectangleF.Intersect(new RectangleF(0,0,1,1),new RectangleF(x,y,w,h));
            } catch (FormatException) {} catch (InvalidCastException) {} catch (OverflowException) {}
            return RectangleF.Empty;
        }
        bool SeparateColumns(int left,int right) {
            return spans[left].Cell!=spans[right].Cell || WideGap(left,right);
        }
        bool WideGap(int left,int right) {
            return (spans[right].Box.Left-spans[left].Box.Right)*(Image==null?Width:Image.Width)>
                   Math.Max(spans[left].Box.Height,spans[right].Box.Height)*(Image==null?Height:Image.Height)*2;
        }
        void BuildVisualRows() {
            visualRows.Clear();spanRows=new int[spans.Count];
            var order=new List<int>();for(int i=0;i<spans.Count;i++)order.Add(i);
            order.Sort(delegate(int a,int b){return (spans[a].Box.Top+spans[a].Box.Height/2).CompareTo(spans[b].Box.Top+spans[b].Box.Height/2);});
            float center=0,height=0;
            foreach(int i in order) {
                RectangleF box=spans[i].Box;float y=box.Top+box.Height/2;
                if(visualRows.Count==0||Math.Abs(y-center)>Math.Min(height,box.Height)*.5f) {
                    visualRows.Add(new List<int>());center=y;height=box.Height;
                }
                spanRows[i]=visualRows.Count-1;visualRows[visualRows.Count-1].Add(i);
            }
            foreach(var row in visualRows)row.Sort(delegate(int a,int b){return spans[a].Box.Left.CompareTo(spans[b].Box.Left);});
        }
        void UpdatePointerSelection() {
            pointerSelection=new List<int>();if(!HasSelection)return;
            int first=anchor,last=head;
            if(spanRows[first]>spanRows[last]||(spanRows[first]==spanRows[last]&&spans[first].Box.Left>spans[last].Box.Left)){first=head;last=anchor;}
            float left=0,right=1;
            RectangleF cell=spans[first].Cell;
            bool insideCell=!cell.IsEmpty && cell==spans[last].Cell;
            // shortcut: infer columns from visible text gaps; use cell metadata when the renderer supplies it.
            if(!insideCell && spanRows[first]!=spanRows[last]) {
                float start=Math.Min(spans[first].Box.Left,spans[last].Box.Left),end=Math.Max(spans[first].Box.Right,spans[last].Box.Right);
                for(int r=spanRows[first];r<=spanRows[last];r++) {
                    var row=visualRows[r];
                    for(int j=1;j<row.Count;j++)if(WideGap(row[j-1],row[j])) {
                        RectangleF a=spans[row[j-1]].Box,b=spans[row[j]].Box;float boundary=(a.Right+b.Left)/2;
                        if(b.Left<=start)left=Math.Max(left,boundary);
                        if(a.Right>=end)right=Math.Min(right,boundary);
                    }
                }
            }
            for(int r=spanRows[first];r<=spanRows[last];r++)foreach(int i in visualRows[r]) {
                if(insideCell && spans[i].Cell!=cell)continue;
                RectangleF box=spans[i].Box;float x=box.Left+box.Width/2;
                if(x<left||x>right)continue;
                if(r==spanRows[first]&&box.Left<spans[first].Box.Left)continue;
                if(r==spanRows[last]&&box.Left>spans[last].Box.Left)continue;
                pointerSelection.Add(i);
            }
        }
        int Nearest(Point point) {
            RectangleF image=ImageBounds;
            if (image.IsEmpty || spans.Count==0) return -1;
            double best=Double.MaxValue; int found=-1;
            RectangleF start=dragging ? ScreenBox(spans[anchor].Box,image) : RectangleF.Empty;
            bool onStartRow=point.Y>=start.Top && point.Y<start.Bottom;
            int bestPriority=-1;
            for (int i=0; i<spans.Count; i++) {
                bool hitsCell=ScreenBox(spans[i].Cell,image).Contains(point);
                int priority=hitsCell ? 2 : onStartRow && spanRows[i]==spanRows[anchor] ? 1 : 0;
                if(priority<bestPriority)continue;
                RectangleF box=ScreenBox(spans[i].Box,image);
                double dx=Math.Max(Math.Max(box.Left-point.X,0),point.X-box.Right);
                double dy=Math.Max(Math.Max(box.Top-point.Y,0),point.Y-box.Bottom);
                double distance=dx*dx+dy*dy;
                if (priority>bestPriority || distance<best) { bestPriority=priority; best=distance; found=i; }
            }
            return found;
        }
        protected override void OnMouseDown(MouseEventArgs e) {
            base.OnMouseDown(e);
            Focus();
            var viewport = Parent as Panel;
            if (Image != null && viewport != null && viewport.AutoScroll && (e.Button==MouseButtons.Middle || (e.Button==MouseButtons.Left && (panMode || panKey || spans.Count==0)))) {
                dragging=false; panning=true; panButton=e.Button;
                // The picture moves while scrolling, so use stable screen coordinates for the drag delta.
                panStart=PointToScreen(e.Location);
                panScroll=new Point(-viewport.AutoScrollPosition.X,-viewport.AutoScrollPosition.Y);
                Capture=true; Cursor=Cursors.SizeAll; return;
            }
            if (e.Button != MouseButtons.Left) return;
            ClearSelection();
            if (!ImageBounds.Contains(e.Location)) return;
            anchor=head=Nearest(e.Location);
            if (anchor<0) return;
            UpdatePointerSelection();dragStart=e.Location; dragging=true; Capture=true; Changed();
        }
        protected override void OnMouseMove(MouseEventArgs e) {
            base.OnMouseMove(e);
            if (panning) {
                var viewport=Parent as Panel;
                if (viewport==null) { CancelPan(); return; }
                Point point=PointToScreen(e.Location);
                int x=Math.Max(0,Math.Min(Math.Max(0,viewport.DisplayRectangle.Width-viewport.ClientSize.Width),panScroll.X+panStart.X-point.X));
                int y=Math.Max(0,Math.Min(Math.Max(0,viewport.DisplayRectangle.Height-viewport.ClientSize.Height),panScroll.Y+panStart.Y-point.Y));
                viewport.AutoScrollPosition=new Point(x,y);var continuous=viewport as PageViewport;if(continuous!=null)continuous.Moved(this);return;
            }
            if (dragging) {
                int next=Nearest(e.Location);
                if (next>=0 && next!=head) { head=next; UpdatePointerSelection(); Changed(); }
            } else {
                int nearest=Nearest(e.Location);
                Cursor=panMode||panKey||spans.Count==0 ? Cursors.SizeAll : nearest>=0 && ScreenBox(spans[nearest]).Contains(e.Location) ? Cursors.IBeam : Cursors.Default;
            }
        }
        protected override void OnMouseUp(MouseEventArgs e) {
            base.OnMouseUp(e);
            if (panning && e.Button==panButton) { panning=false; Capture=false; Cursor=panMode||panKey ? Cursors.SizeAll : Cursors.Default;var continuous=Parent as PageViewport;if(continuous!=null)continuous.Moved(this);return; }
            if (e.Button!=MouseButtons.Left || !dragging) return;
            head=Nearest(e.Location); dragging=false; Capture=false;
            if (Math.Abs(e.X-dragStart.X)+Math.Abs(e.Y-dragStart.Y)<3) anchor=head=-1;
            UpdatePointerSelection();
            Changed();
        }
        protected override void OnMouseCaptureChanged(EventArgs e) { base.OnMouseCaptureChanged(e); if (!Capture) { dragging=false; panning=false; Cursor=panMode||panKey ? Cursors.SizeAll : Cursors.Default; } }
        protected override void OnLostFocus(EventArgs e) { CancelPan(); base.OnLostFocus(e); }
        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            if (!HasSelection || Image==null) return;
            var rectangles=new List<RectangleF>();
            int previous=-1;
            foreach(int i in SelectedIndices()) {
                if (previous<0 || spanRows[i]!=spanRows[previous] || SeparateColumns(previous,i)) rectangles.Add(spans[i].Box);
                else rectangles[rectangles.Count-1]=RectangleF.Union(rectangles[rectangles.Count-1],spans[i].Box);
                previous=i;
            }
            using (var attributes=new System.Drawing.Imaging.ImageAttributes()) {
                // Invert the selected image area to keep the black/white selection legible.
                attributes.SetColorMatrix(new System.Drawing.Imaging.ColorMatrix(new float[][] {
                    new float[]{-1,0,0,0,0}, new float[]{0,-1,0,0,0}, new float[]{0,0,-1,0,0},
                    new float[]{0,0,0,1,0}, new float[]{1,1,1,0,1} }));
                RectangleF image=ImageBounds;
                foreach (RectangleF box in rectangles) {
                    var target=Rectangle.Round(new RectangleF(image.X+box.X*image.Width,image.Y+box.Y*image.Height,box.Width*image.Width,box.Height*image.Height));
                    if (target.Width<=0 || target.Height<=0) continue;
                    e.Graphics.DrawImage(Image,target,box.X*Image.Width,box.Y*Image.Height,box.Width*Image.Width,box.Height*Image.Height,GraphicsUnit.Pixel,attributes);
                    e.Graphics.DrawRectangle(Pens.Black,target.X,target.Y,Math.Max(0,target.Width-1),Math.Max(0,target.Height-1));
                }
            }
        }
    }
    public class ImagePreviewWindow : Form {
        readonly Panel viewport = new Panel { Dock = DockStyle.Fill, AutoScroll = true, BackColor = Color.White };
        readonly SelectablePictureBox imageView = new SelectablePictureBox { SizeMode = PictureBoxSizeMode.Zoom, BackColor = Color.White, PanMode = true, AccessibleName = "图片预览，可滚轮缩放、左键拖动，双击还原适应窗口" };
        readonly Label hint = new Label { Dock = DockStyle.Bottom, Height = 48, TextAlign = ContentAlignment.MiddleCenter, BackColor = Color.White, ForeColor = Color.Black };
        readonly Button copyText = new MonochromeButton { Text = "复制全部文字", AccessibleName = "复制图片文字", Width = 124, Height = 32, FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.Black };
        readonly Button dragToggle = new MonochromeButton { Text = "拖动图片", AccessibleName = "切换拖动图片或选择文字", Width = 96, Height = 32, FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.Black };
        readonly string fullText;
        double zoom = 1;
        bool fit = true, layingOut;
        public ImagePreviewWindow(Image image, string title, object textSpans = null, string text = "") {
            Text = title + " · 图片预览";
            BackColor = Color.White; ForeColor = Color.Black;
            Font = new Font("Microsoft YaHei UI", 9);
            AutoScaleMode = AutoScaleMode.Dpi;
            StartPosition = FormStartPosition.CenterParent;
            Rectangle area = Screen.FromPoint(Cursor.Position).WorkingArea;
            Size = new Size(Math.Min(1100, area.Width), Math.Min(820, area.Height));
            MinimumSize = new Size(360, 280);
            viewport.Controls.Add(imageView);
            var tools = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = 38, BackColor = Color.White };
            copyText.FlatAppearance.BorderSize = dragToggle.FlatAppearance.BorderSize = 0;
            tools.Controls.AddRange(new Control[] { copyText, dragToggle });
            Controls.Add(viewport); Controls.Add(hint); Controls.Add(tools);
            // Own the pixels so switching files or closing the source cannot invalidate this window.
            imageView.Image = new Bitmap(image);
            imageView.SetTextLayer(textSpans);
            fullText = String.IsNullOrEmpty(text) ? imageView.SearchableText : text;
            copyText.Enabled = !String.IsNullOrWhiteSpace(fullText);
            dragToggle.Enabled = imageView.TextLayer.Count > 0;
            SetDragMode(!dragToggle.Enabled);
            imageView.AccessibleName = "图片预览，可拖选文字后 Ctrl+C；滚轮缩放；中键或空格加左键拖动";
            copyText.Click += delegate { CopyText(); };
            dragToggle.Click += delegate { SetDragMode(!imageView.PanMode); imageView.Focus(); };
            imageView.SelectionChanged += delegate { copyText.Text = imageView.HasSelection ? "复制选中" : "复制全部文字"; };
            imageView.KeyDown += delegate(object sender, KeyEventArgs e) { if (e.KeyCode == Keys.Space) { imageView.SetPanKey(true); e.SuppressKeyPress = true; } };
            imageView.KeyUp += delegate(object sender, KeyEventArgs e) { if (e.KeyCode == Keys.Space) { imageView.SetPanKey(false); e.SuppressKeyPress = true; } };
            viewport.Resize += delegate { LayoutImage(); };
            MouseEventHandler wheel = delegate(object sender, MouseEventArgs e) {
                var handled = e as HandledMouseEventArgs; if (handled != null) handled.Handled = true;
                if (e.Delta == 0) return;
                Point anchor = sender == imageView ? viewport.PointToClient(imageView.PointToScreen(e.Location)) : e.Location;
                ZoomImage(zoom * Math.Pow(1.25, e.Delta / 120.0), anchor);
            };
            imageView.MouseWheel += wheel; imageView.ZoomWheel += wheel; viewport.MouseWheel += wheel;
            imageView.MouseDoubleClick += delegate(object sender, MouseEventArgs e) { if (e.Button == MouseButtons.Left) FitImage(); };
            Deactivate += delegate { imageView.CancelPan(); };
            Shown += delegate { LayoutImage(); imageView.Focus(); };
        }
        void SetDragMode(bool enabled) {
            imageView.CancelPan(); imageView.PanMode = enabled;
            dragToggle.BackColor = enabled ? Color.Black : Color.White;
            dragToggle.ForeColor = enabled ? Color.White : Color.Black;
        }
        string TextToCopy() { return imageView.HasSelection ? imageView.SelectedText : fullText; }
        void CopyText() {
            string text = TextToCopy();
            if (String.IsNullOrWhiteSpace(text)) return;
            try { Clipboard.SetText(text); copyText.Text = "已复制"; }
            catch (System.Runtime.InteropServices.ExternalException) { hint.Text = "剪贴板暂时无法访问，请重试。"; }
        }
        void FitImage() { imageView.CancelPan(); fit = true; LayoutImage(); }
        void LayoutImage() {
            if (layingOut || IsDisposed || imageView.Image == null) return;
            layingOut = true;
            try {
                if (fit) {
                    viewport.AutoScrollMinSize = Size.Empty;
                    viewport.AutoScroll = false;
                    viewport.AutoScrollPosition = Point.Empty;
                    int width = viewport.ClientSize.Width;
                    int height = viewport.ClientSize.Height;
                    zoom = Math.Min(16, Math.Min((double)Math.Max(1, width - 2) / imageView.Image.Width, (double)Math.Max(1, height - 2) / imageView.Image.Height));
                } else viewport.AutoScroll = true;
                Size size = new Size(Math.Max(1, (int)Math.Round(imageView.Image.Width * zoom)), Math.Max(1, (int)Math.Round(imageView.Image.Height * zoom)));
                if (!fit) viewport.AutoScrollMinSize = size;
                imageView.Size = size;
                Point scroll = viewport.AutoScrollPosition;
                imageView.Location = new Point(Math.Max(0, (viewport.ClientSize.Width - size.Width) / 2) + scroll.X, Math.Max(0, (viewport.ClientSize.Height - size.Height) / 2) + scroll.Y);
                hint.Text = Math.Round(zoom * 100) + "% · " + (copyText.Enabled ? "拖选文字后 Ctrl+C 复制" : "暂无可复制文字") + "\r\n滚轮缩放 · 空格/中键拖动 · 0 还原 · Esc 关闭";
                hint.Width = ClientSize.Width;
            } finally { layingOut = false; }
        }
        void ZoomImage(double scale, Point anchor) {
            imageView.CancelPan();
            double x = (double)(anchor.X - imageView.Left) / Math.Max(1, imageView.Width);
            double y = (double)(anchor.Y - imageView.Top) / Math.Max(1, imageView.Height);
            fit = false; zoom = Math.Max(.01, Math.Min(16, scale));
            viewport.AutoScrollPosition = Point.Empty;
            LayoutImage();
            viewport.AutoScrollPosition = new Point(Math.Max(0, (int)Math.Round(x * imageView.Width - anchor.X)), Math.Max(0, (int)Math.Round(y * imageView.Height - anchor.Y)));
        }
        protected override bool ProcessCmdKey(ref Message message, Keys keyData) {
            if (keyData == Keys.Escape) { Close(); return true; }
            if (keyData == (Keys.Control | Keys.C)) { CopyText(); return true; }
            if (keyData == (Keys.Control | Keys.A)) { SetDragMode(false); imageView.SelectAllText(); return true; }
            if (keyData == Keys.D0 || keyData == Keys.NumPad0) { FitImage(); return true; }
            return base.ProcessCmdKey(ref message, keyData);
        }
        protected override void Dispose(bool disposing) {
            if (disposing && imageView.Image != null) {
                Image image = imageView.Image; imageView.Image = null; image.Dispose();
            }
            base.Dispose(disposing);
        }
    }
    public class ReflowDocument {
        class Block {
            public string Kind, Text, PictureHex;
            public int Size, Width, Height;
            public List<List<string>> Rows = new List<List<string>>();
        }
        readonly List<Block> blocks = new List<Block>();
        static string Escape(string text) {
            var escaped = new StringBuilder();
            foreach(char c in text ?? "") {
                if(c=='\\' || c=='{' || c=='}') escaped.Append('\\').Append(c);
                else if(c=='\n') escaped.Append(@"\line ");
                else if(c=='\r') {}
                else if(c=='\t') escaped.Append(@"\tab ");
                else if(c>127) escaped.Append(@"\u").Append((int)(short)c).Append('?');
                else escaped.Append(c);
            }
            return escaped.ToString();
        }
        public ReflowDocument(object data, Image page) {
            var rows=data as System.Collections.IEnumerable;
            if(rows==null)return;
            foreach(object row in rows) {
                var item=row as Dictionary<string,object>;
                if(item==null || !item.ContainsKey("kind"))continue;
                var block=new Block {Kind=Convert.ToString(item["kind"]),Text=item.ContainsKey("text")?Convert.ToString(item["text"]):"",Size=item.ContainsKey("size")?Math.Max(10,Math.Min(34,Convert.ToInt32(item["size"]))):11};
                if(block.Kind=="image" && page!=null && item.ContainsKey("box")) {
                    var box=item["box"] as System.Collections.IList;
                    if(box==null || box.Count!=4)continue;
                    float x=Convert.ToSingle(box[0]),y=Convert.ToSingle(box[1]),w=Convert.ToSingle(box[2]),h=Convert.ToSingle(box[3]);
                    if(Single.IsNaN(x+y+w+h) || Single.IsInfinity(x+y+w+h))continue;
                    Rectangle crop=Rectangle.Intersect(new Rectangle(Point.Empty,page.Size),Rectangle.Round(new RectangleF(x*page.Width,y*page.Height,w*page.Width,h*page.Height)));
                    if(crop.Width<=0 || crop.Height<=0)continue;
                    double ratio=Math.Min(1,1000.0/Math.Max(crop.Width,crop.Height));
                    block.Width=Math.Max(1,(int)(crop.Width*ratio));block.Height=Math.Max(1,(int)(crop.Height*ratio));
                    using(var image=new Bitmap(block.Width,block.Height,System.Drawing.Imaging.PixelFormat.Format24bppRgb)) {
                        using(var graphics=Graphics.FromImage(image)) {graphics.Clear(Color.White);graphics.DrawImage(page,new Rectangle(0,0,image.Width,image.Height),crop,GraphicsUnit.Pixel);}
                        using(var stream=new MemoryStream()){image.Save(stream,System.Drawing.Imaging.ImageFormat.Bmp);var bytes=stream.ToArray();block.PictureHex=BitConverter.ToString(bytes,14).Replace("-","");}
                    }
                }
                if(block.Kind=="table" && item.ContainsKey("rows")) {
                    var table=item["rows"] as System.Collections.IEnumerable;
                    if(table!=null)foreach(object record in table){
                        var cells=record as System.Collections.IEnumerable;var values=new List<string>();
                        if(cells!=null)foreach(object cell in cells)values.Add(Convert.ToString(cell));
                        if(values.Count>0)block.Rows.Add(values);
                    }
                }
                blocks.Add(block);
            }
        }
        public bool HasContent { get { return blocks.Count>0; } }
        public string Build(int widthTwips) {
            widthTwips=Math.Max(1800,widthTwips);
            var rtf=new StringBuilder(@"{\rtf1\ansi\deff0{\fonttbl{\f0 Microsoft YaHei UI;}}\viewkind4\uc1\f0\fs22 ");
            foreach(var block in blocks) {
                if(block.Kind=="image" && !String.IsNullOrEmpty(block.PictureHex)) {
                    int width=Math.Min(widthTwips,block.Width*15),height=Math.Max(1,(int)((double)width*block.Height/block.Width));
                    rtf.Append(@"\pard\qc\sa160 {\pict\dibitmap0\wbmbitspixel24\wbmplanes1\wbmwidthbytes"+(((block.Width*3+3)/4)*4)+@"\picw").Append(block.Width).Append(@"\pich").Append(block.Height).Append(@"\picwgoal").Append(width).Append(@"\pichgoal").Append(height).Append(' ').Append(block.PictureHex).Append(@"}\par ");
                } else if(block.Kind=="table") {
                    int columns=0;foreach(var row in block.Rows)columns=Math.Max(columns,row.Count);
                    columns=Math.Min(12,columns);if(columns==0)continue;
                    for(int row=0;row<block.Rows.Count;row++) {
                        rtf.Append(@"\trowd\trgaph90\trleft0 ");
                        for(int col=1;col<=columns;col++)rtf.Append(@"\clbrdrt\brdrs\brdrw10\clbrdrl\brdrs\brdrw10\clbrdrb\brdrs\brdrw10\clbrdrr\brdrs\brdrw10\cellx").Append(widthTwips*col/columns);
                        for(int col=0;col<columns;col++)rtf.Append(@"\pard\intbl\ql\fs20 ").Append(row==0?@"\b ":@"\b0 ").Append(Escape(col<block.Rows[row].Count?block.Rows[row][col]:"")).Append(@"\cell ");
                        rtf.Append(@"\row ");
                    }
                    rtf.Append(@"\pard\b0\fs22\sa120\par ");
                } else if(!String.IsNullOrWhiteSpace(block.Text)) {
                    rtf.Append(block.Kind=="heading"?@"\pard\ql\sb160\sa120\b ":@"\pard\qj\sa140\b0 ");
                    rtf.Append(@"\fs").Append(block.Size*2).Append(' ').Append(Escape(block.Text)).Append(@"\par ");
                }
            }
            return rtf.Append('}').ToString();
        }
    }
    public class CachedPreview {
        public int Version = 1, Page;
        public string Path, SavedUtc, Text, Details, Stats;
        public bool FixedColumns;
        public Dictionary<string,object> Result;
    }
    public class PreviewCache {
        public const int MaxEntries = 16;
        public const long MaxBytes = 64L * 1024 * 1024, MaxEntryBytes = 16L * 1024 * 1024;
        readonly string directory;
        public PreviewCache() : this(System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"FileLens\PreviewCache")) {}
        public PreviewCache(string directory) { this.directory = directory; }
        string CachePath(string path, int page) {
            using (var hash = System.Security.Cryptography.SHA256.Create())
                return System.IO.Path.Combine(directory, BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(System.IO.Path.GetFullPath(path).ToUpperInvariant()+"|"+page))).Replace("-", "")+".json");
        }
        static JavaScriptSerializer Serializer() { return new JavaScriptSerializer { MaxJsonLength = 20 * 1024 * 1024 }; }
        public CachedPreview Get(string path, int page) {
            try {
                string file = CachePath(path,page);
                var info = new FileInfo(file);
                if (!info.Exists || info.Length > MaxEntryBytes || (info.Attributes & FileAttributes.ReparsePoint) != 0) return null;
                var item = Serializer().Deserialize<CachedPreview>(File.ReadAllText(file,Encoding.UTF8));
                DateTime saved;
                if (item == null || item.Version != 1 || item.Page != page || !String.Equals(item.Path,System.IO.Path.GetFullPath(path),StringComparison.OrdinalIgnoreCase) ||
                    !DateTime.TryParse(item.SavedUtc,System.Globalization.CultureInfo.InvariantCulture,System.Globalization.DateTimeStyles.RoundtripKind,out saved) ||
                    saved.ToUniversalTime() > DateTime.UtcNow.AddMinutes(5) || item.Text == null) return null;
                if (saved.ToUniversalTime() < DateTime.UtcNow.AddHours(-24)) { File.Delete(file); return null; }
                return item;
            } catch (IOException) {} catch (UnauthorizedAccessException) {} catch (ArgumentException) {} catch (InvalidOperationException) {} catch (System.Security.SecurityException) {}
            return null;
        }
        public void Save(CachedPreview item) {
            string staging = null;
            try {
                Directory.CreateDirectory(directory);
                byte[] data = Encoding.UTF8.GetBytes(Serializer().Serialize(item));
                if (data.Length > MaxEntryBytes) return;
                string file = CachePath(item.Path,item.Page);
                staging = System.IO.Path.Combine(directory,Guid.NewGuid().ToString("N")+".pending");
                File.WriteAllBytes(staging,data);
                if (File.Exists(file)) File.Replace(staging,file,null); else File.Move(staging,file);
                staging = null;
                var files = new List<FileInfo>(new DirectoryInfo(directory).GetFiles("*.json"));
                files.Sort(delegate(FileInfo a,FileInfo b) {return b.LastWriteTimeUtc.CompareTo(a.LastWriteTimeUtc);});
                long total = 0;
                for(int i=0;i<files.Count;i++) {
                    total += files[i].Length;
                    if (i >= MaxEntries || total > MaxBytes || files[i].LastWriteTimeUtc < DateTime.UtcNow.AddHours(-24)) files[i].Delete();
                }
            } catch (IOException) {} catch (UnauthorizedAccessException) {} catch (ArgumentException) {} catch (InvalidOperationException) {} catch (System.Security.SecurityException) {}
            finally { if (staging != null) try { File.Delete(staging); } catch (IOException) {} catch (UnauthorizedAccessException) {} }
        }
    }
    public class MainWindow : Form {
        const int Limit = 5 * 1024 * 1024;
        const int MaxRetries = 3;
        readonly PreviewCache previewCache;
        Timer retryTimer = new Timer { Interval = 1000 };
        int retryAttempts, retryPage;
        bool showingCached, sourceIsText;
        string fallbackText = "";
        bool fallbackFixed, hexAvailable, hexExpanded;
        string previewNotice="";
        Button hexToggle,panToggle;
        Label cacheBanner = new Label { Dock = DockStyle.Top, Height = 48, Visible = false, AutoEllipsis = true };
        RichTextBox details = new RichTextBox { ReadOnly = true, BorderStyle = BorderStyle.None, DetectUrls = false, ScrollBars = RichTextBoxScrollBars.Vertical, BackColor = Color.White };
        Button copyDiagnostics;
        RichTextBox preview = new RichTextBox();
        readonly Font readingFont = new Font("Microsoft YaHei UI", 11), columnsFont = new Font("Consolas", 11);
        SelectablePictureBox picture = new SelectablePictureBox();
        readonly ToolTip imageTip = new ToolTip();
        PageViewport pageViewport = new PageViewport { Dock = DockStyle.Fill, AutoScroll = true, Visible = false };
        FlowLayoutPanel zoomTools = new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize=true, AutoSizeMode=AutoSizeMode.GrowAndShrink, MinimumSize=new Size(0,38), WrapContents=true, Visible = false };
        Label zoomLabel = new Label { AutoSize = true, Margin = new Padding(8, 8, 8, 0) };
        class PreviewJob {
            public Task<Dictionary<string,object>> Work;
            public string RenderedUtc;
        }
        readonly Dictionary<int,PreviewJob> pageJobs=new Dictionary<int,PreviewJob>();
        readonly List<int> pageJobOrder=new List<int>();
        string pageJobsVersion;
        Task pendingPrefetch;
        double pageZoom = 1;
        double wheelPixels;

        bool fitPage = true, fitWidth, layingOutPage, closing, loadingPage;
        readonly List<string> directoryFiles = new List<string>();
        Button previousFile, nextFile, openDefault, openWith, locateSource, jumpPage;
        Label filePosition = new Label { AutoEllipsis = true };
        TextBox pageNumber = new TextBox { Width=52, AccessibleName="跳转页码" };
        FlowLayoutPanel findBar = new FlowLayoutPanel { Dock=DockStyle.Top, AutoSize=true, WrapContents=true, Visible=false };
        TextBox findInput = new TextBox { Width=128, AccessibleName="当前页查找关键词" };
        Label findStatus = new Label { AutoSize=true, Margin=new Padding(3,7,3,0) };
        readonly List<int> findMatches = new List<int>();
        string findSource="", findNeedle="";
        int findIndex=-1;
        bool findTruncated;
        FlowLayoutPanel navigation = new FlowLayoutPanel { AutoSize=true, AutoSizeMode=AutoSizeMode.GrowAndShrink, WrapContents=true };
        Button previous = new MonochromeButton(), next = new MonochromeButton();
        Label pageLabel = new Label();
        string currentPath;
        string pageText = "";
        bool showOriginalLayout=true;
        int requestedPage=-1, documentEpoch;
        Dictionary<string,object> currentPageResult;
        ReflowDocument currentFlow;
        int flowWidth = -1;
        Timer flowResize = new Timer { Interval = 150 };
        Button copyContent, selectText, copyImage;
        int currentPage, pageCount, generation;
        readonly Color ink = Color.Black, muted = Color.Black, paper = Color.White, accent = Color.Black;
        Label documentTitle = new Label(), documentMeta = new Label(), fileStats = new Label();
        FlowLayoutPanel recentFiles = new FlowLayoutPanel();
        ByteChart chart = new ByteChart();
        Panel inspector = new Panel();
        readonly List<string> recentPaths = new List<string>();
        Label Caption(string text, int size, Color color) {
            return new Label { Text = text, AutoSize = false, ForeColor = color, Font = new Font("Microsoft YaHei UI", size), BackColor = Color.Transparent };
        }
        Button ActionButton(string text) {
            var b = new MonochromeButton { Text = text, AccessibleName = text, FlatStyle = FlatStyle.Flat, Height = 36, BackColor = paper, ForeColor = ink, Cursor = Cursors.Hand };
            b.FlatAppearance.BorderSize = 0; b.FlatAppearance.BorderColor = Color.Black;
            b.FlatAppearance.MouseOverBackColor = Color.White;
            b.FlatAppearance.MouseDownBackColor = Color.White;
            return b;
        }
        public MainWindow(string file) : this(file, new PreviewCache()) {}
        public MainWindow(string file, PreviewCache cache) {
            previewCache = cache;
            retryTimer.Tick += delegate { retryTimer.Stop(); if (!closing && !IsDisposed && retryAttempts < MaxRetries) { retryAttempts++; LoadFileAttempt(currentPath,retryPage); } };
            Text = "FileLens · 文件阅读"; Size = new Size(1180, 800); MinimumSize = new Size(760, 560);
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            StartPosition = FormStartPosition.CenterScreen; BackColor = paper;
            Font = new Font("Microsoft YaHei UI", 9); ForeColor = ink; AutoScaleMode = AutoScaleMode.Dpi;
            var sidebar = new Panel { Dock = DockStyle.Left, Width = 188, BackColor = Color.White, Padding = new Padding(16) };
            sidebar.Paint += delegate(object sender, PaintEventArgs e) { e.Graphics.DrawLine(Pens.Black, sidebar.ClientSize.Width - 1, 0, sidebar.ClientSize.Width - 1, sidebar.ClientSize.Height); };
            var brand = Caption("FileLens", 19, accent); brand.SetBounds(16, 20, 156, 38); sidebar.Controls.Add(brand);
            var subtitle = Caption("文件阅读器", 9, muted); subtitle.SetBounds(18, 60, 150, 24); sidebar.Controls.Add(subtitle);
            var open = ActionButton("打开文件   Ctrl+O"); open.SetBounds(16, 104, 156, 40); open.BackColor = Color.Black; open.ForeColor = Color.White; sidebar.Controls.Add(open);
            var section = Caption("同目录浏览", 9, muted); section.SetBounds(18, 170, 150, 22); sidebar.Controls.Add(section);
            previousFile=ActionButton("上一文件");previousFile.SetBounds(12,198,80,32);previousFile.Enabled=false;sidebar.Controls.Add(previousFile);
            nextFile=ActionButton("下一文件");nextFile.SetBounds(96,198,80,32);nextFile.Enabled=false;sidebar.Controls.Add(nextFile);
            previousFile.Click+=delegate{NavigateFile(-1);};nextFile.Click+=delegate{NavigateFile(1);};
            filePosition.SetBounds(18,238,150,22);sidebar.Controls.Add(filePosition);
            openDefault=ActionButton("默认应用打开");openDefault.SetBounds(12,276,164,32);openDefault.Enabled=false;sidebar.Controls.Add(openDefault);
            openWith=ActionButton("打开方式…");openWith.SetBounds(12,312,164,32);openWith.Enabled=false;sidebar.Controls.Add(openWith);
            locateSource=ActionButton("定位源文件");locateSource.SetBounds(12,348,164,32);locateSource.Enabled=false;sidebar.Controls.Add(locateSource);
            openDefault.Click+=delegate{OpenSource(false);};openWith.Click+=delegate{OpenSource(false,true);};locateSource.Click+=delegate{OpenSource(true);};
            copyDiagnostics = ActionButton("复制诊断信息"); copyDiagnostics.Dock = DockStyle.Top; copyDiagnostics.Height = 36; copyDiagnostics.Enabled = false;
            copyDiagnostics.Click += delegate { CopyDiagnostics(); };
            details.TextChanged += delegate { copyDiagnostics.Enabled = !String.IsNullOrEmpty(currentPath) && !String.IsNullOrEmpty(details.Text); };
            var recent = Caption("最近打开", 9, muted); recent.SetBounds(18, 406, 150, 22); sidebar.Controls.Add(recent);
            recentFiles.SetBounds(12, 438, 164, 220);
            sidebar.Resize+=delegate{recentFiles.Height=Math.Max(0,sidebar.ClientSize.Height-recentFiles.Top-54);};
            recentFiles.FlowDirection = FlowDirection.TopDown; recentFiles.WrapContents = false; recentFiles.AutoScroll = true; sidebar.Controls.Add(recentFiles);
            var local = Caption("本地处理 · 只读预览", 8, muted); local.Dock=DockStyle.Bottom;local.Height=28; sidebar.Controls.Add(local);
            var workspace = new Panel { Dock = DockStyle.Fill, Padding = new Padding(20, 12, 20, 12) };
            var heading = new Panel { Dock = DockStyle.Top, Height = 78 };
            var infoToggle = ActionButton("文档信息"); infoToggle.Name = "infoToggle"; infoToggle.Dock = DockStyle.Right; infoToggle.Width = 90;
            var titleArea = new Panel { Dock = DockStyle.Fill };
            documentTitle = Caption("打开文件，开始阅读", 18, ink); documentTitle.Dock = DockStyle.Top; documentTitle.Height = 38; documentTitle.AutoEllipsis = true;
            documentMeta = Caption("文本、图片、PDF 与 Office 文件", 9, muted); documentMeta.Dock = DockStyle.Top; documentMeta.Height = 30; documentMeta.AutoEllipsis = true;
            titleArea.Controls.Add(documentMeta); titleArea.Controls.Add(documentTitle);
            heading.Controls.Add(titleArea); heading.Controls.Add(infoToggle);
            inspector.Dock = DockStyle.Right; inspector.Width = 252; inspector.Padding = new Padding(20, 0, 0, 0); inspector.Visible = false; inspector.AutoScroll = true;
            var infoContent = new Panel { Dock = DockStyle.Top, Height = 720 };
            infoToggle.Click += delegate { inspector.Visible = !inspector.Visible; infoToggle.Text = inspector.Visible ? "收起信息" : "文档信息"; };
            var infoTitle = Caption("文档信息", 11, ink); infoTitle.Dock = DockStyle.Top; infoTitle.Height = 39;
            details.Dock = DockStyle.Top; details.Height = 170; details.ForeColor = muted; details.Font = new Font("Microsoft YaHei UI", 9); details.Padding = new Padding(0, 6, 0, 4);
            fileStats = Caption("尚未选择文件", 9, accent); fileStats.Dock = DockStyle.Top; fileStats.Height = 42;
            chart.Dock = DockStyle.Top; chart.Height = 210;
            var hint = Caption("阅读提示\r\n\r\n默认保留原始版式，滚轮连续阅读相邻页面；可切换到「自适应预览」换行、对齐并直接复制文字。图片可直接复制；图片与扫描 PDF 自动识别文字，识别结果请核对。\r\n\r\n文件识别仅供参考，不代表文件安全。", 9, muted); hint.Dock = DockStyle.Fill;
            infoContent.Controls.Add(hint); infoContent.Controls.Add(chart); infoContent.Controls.Add(fileStats); infoContent.Controls.Add(details); infoContent.Controls.Add(copyDiagnostics); infoContent.Controls.Add(infoTitle); inspector.Controls.Add(infoContent);
            var sheet = new ReadingSheet { Dock = DockStyle.Fill, BackColor = Color.White, Padding = new Padding(8, 12, 8, 0), BorderStyle = BorderStyle.None };
            preview.Dock = DockStyle.Fill; preview.Multiline = true; preview.ReadOnly = true; preview.HideSelection=false; preview.BorderStyle = BorderStyle.None;
            preview.BackColor = Color.White; preview.ForeColor = ink; preview.DetectUrls = false;
            preview.ScrollBars = RichTextBoxScrollBars.Vertical; preview.WordWrap = true; preview.Font = readingFont;
            preview.RightMargin = 0;
            SetPreviewText("欢迎使用 FileLens\r\n\r\n点击左侧「打开文件」，或按 Ctrl+O。\r\n\r\n支持文本、图片、PDF 和 Office 文件预览。\r\n\r\nCtrl+F  查找当前页\r\nAlt+← / →  浏览同目录文件\r\n\r\n文件仅在本地读取，不修改源文件。", false);
            picture.Dock = DockStyle.None; picture.SizeMode = PictureBoxSizeMode.Zoom; picture.BackColor = Color.White; picture.Visible = false;
            imageTip.SetToolTip(picture, "双击图片或按 Enter，在独立窗口预览；Esc 关闭预览窗口。");
            picture.AccessibleDescription = "双击图片或按 Enter，在独立窗口预览。";
            picture.MouseDoubleClick += delegate(object sender, MouseEventArgs e) {
                if (e.Button == MouseButtons.Left && picture.ImageBounds.Contains(e.Location)) OpenImagePreview();
            };
            picture.KeyDown += delegate(object sender, KeyEventArgs e) {
                if (e.KeyCode == Keys.Enter) { OpenImagePreview(); e.SuppressKeyPress = true; }
            };
            pageViewport.Controls.Add(picture);
            pageViewport.Resize += delegate { LayoutPageImage(); };
            pageViewport.PageInView+=delegate(int page){if(!layingOutPage&&!closing&&!picture.Capture&&page!=currentPage&&!(loadingPage&&requestedPage==page))StartWorker(page);};
            pageViewport.MouseDown+=delegate(object sender,MouseEventArgs e){
                if(!pageViewport.Continuous)return;int page=pageViewport.PageAt(-pageViewport.AutoScrollPosition.Y+e.Y);PreviewJob job;
                if(page==currentPage||!pageViewport.PageBounds(page).Contains(e.Location)||!pageJobs.TryGetValue(page,out job)||!job.Work.IsCompleted||job.Work.IsFaulted||job.Work.IsCanceled||job.Work.Result.ContainsKey("error")||PreviewVersion(currentPath)!=pageJobsVersion)return;
                Point screen=pageViewport.PointToScreen(e.Location);generation++;loadingPage=false;showOriginalLayout=true;ApplyWorkerResult(job.Work.Result);UpdatePageNavigation();SavePreviewAt(job.Work.Result,page,job.RenderedUtc);Point point=picture.PointToClient(screen);picture.BeginPointer(new MouseEventArgs(e.Button,e.Clicks,point.X,point.Y,e.Delta));
            };
            pageViewport.ReadingWheel+=delegate(object sender,MouseEventArgs e){ReadPageWheel(e.Delta,ModifierKeys,e.Location);};
            picture.MouseWheel+=delegate(object sender,MouseEventArgs e){
                var handled=e as HandledMouseEventArgs;if(handled!=null)handled.Handled=true;
                ReadPageWheel(e.Delta,ModifierKeys,pageViewport.PointToClient(picture.PointToScreen(e.Location)));
            };
            var zoomOut = ActionButton("−"); zoomOut.Width = 36; zoomOut.Height = 30;
            var zoomIn = ActionButton("＋"); zoomIn.Width = 36; zoomIn.Height = 30;
            var actualSize = ActionButton("100%"); actualSize.Width = 60; actualSize.Height = 30;
            panToggle=ActionButton("拖动");var pan=panToggle; pan.Width=60; pan.Height=30;
            pan.AccessibleDescription="切换左键拖动页面；也可用中键或空格加左键拖动。";
            pan.Click += delegate { SetPanMode(!picture.PanMode); picture.Focus(); };
            var fit = ActionButton("适应窗口"); fit.Width = 86; fit.Height = 30;
            zoomOut.AccessibleName = "缩小原始页面"; zoomIn.AccessibleName = "放大原始页面";
            zoomOut.Click += delegate { ZoomPage(pageZoom / 1.25, new Point(pageViewport.ClientSize.Width/2, pageViewport.ClientSize.Height/2)); };
            zoomIn.Click += delegate { ZoomPage(pageZoom * 1.25, new Point(pageViewport.ClientSize.Width/2, pageViewport.ClientSize.Height/2)); };
            actualSize.Click += delegate { ZoomPage(1, new Point(pageViewport.ClientSize.Width/2, pageViewport.ClientSize.Height/2)); };
            fit.Click += delegate { fitWidth=false; fitPage = true; ResetViewPosition(); LayoutPageImage(); };
            picture.ZoomWheel += delegate(object sender, MouseEventArgs e) { ReadPageWheel(e.Delta,Keys.Control,pageViewport.PointToClient(picture.PointToScreen(e.Location))); };
            var widthFit=ActionButton("适应宽度");widthFit.Width=86;widthFit.Height=30;
            widthFit.Click+=delegate{fitWidth=true;fitPage=false;ResetViewPosition();LayoutPageImage();};
            zoomTools.Controls.AddRange(new Control[] { zoomOut, zoomIn, actualSize, fit, widthFit, pan, zoomLabel });
            navigation.Dock = DockStyle.Bottom; navigation.Height = 47; navigation.Visible = false;
            previous.Text = "← 上一页"; next.Text = "下一页 →";
            foreach (Button b in new Button[] { previous, next }) { b.FlatStyle = FlatStyle.Flat; b.FlatAppearance.BorderSize = 0; b.ForeColor = accent; b.Cursor = Cursors.Hand; }
            previous.Size=new Size(84,30);next.Size=new Size(84,30);pageLabel.AutoSize=true;pageLabel.Margin=new Padding(3,7,3,0);pageLabel.ForeColor=muted;
            pageNumber.Margin=new Padding(3,5,3,3);pageNumber.Enabled=false;
            jumpPage=ActionButton("跳转");jumpPage.Size=new Size(50,30);jumpPage.Enabled=false;jumpPage.Click+=delegate{JumpToPage();};
            pageNumber.KeyDown+=delegate(object sender,KeyEventArgs e){if(e.KeyCode==Keys.Enter){JumpToPage();e.SuppressKeyPress=true;}};
            navigation.Controls.AddRange(new Control[]{previous,next,pageNumber,pageLabel,jumpPage});
            previous.Click += delegate { if (currentPage > 0) RequestPage(currentPage - 1); };
            next.Click += delegate { if (currentPage + 1 < pageCount) RequestPage(currentPage + 1); };
            var findPrevious=ActionButton("上一处");findPrevious.Size=new Size(68,30);findPrevious.Click+=delegate{FindMatch(-1);};
            var findNext=ActionButton("下一处");findNext.Size=new Size(68,30);findNext.Click+=delegate{FindMatch(1);};
            var closeFind=ActionButton("关闭");closeFind.Size=new Size(56,30);closeFind.Click+=delegate{HideFind();};
            findInput.Margin=new Padding(3,5,3,3);findInput.TextChanged+=delegate{ResetFind();};
            findInput.KeyDown+=delegate(object sender,KeyEventArgs e){if(e.KeyCode==Keys.Enter){FindMatch(e.Shift?-1:1);e.SuppressKeyPress=true;}};
            findBar.Controls.AddRange(new Control[]{findInput,findPrevious,findNext,closeFind,findStatus});
            var readingTools = new FlowLayoutPanel { Dock=DockStyle.Top, AutoSize=true, AutoSizeMode=AutoSizeMode.GrowAndShrink, MinimumSize=new Size(0,44), WrapContents=true };
            selectText = ActionButton("原始版式"); selectText.SetBounds(0, 0, 100, 32); selectText.Enabled = false;
            copyContent = ActionButton("复制内容"); copyContent.SetBounds(112, 0, 100, 32); copyContent.Enabled = false;
            selectText.Click += delegate { showOriginalLayout = !showOriginalLayout; ApplyPageView(); if (!showOriginalLayout) preview.Focus(); else picture.Focus(); };
            copyContent.Click += delegate { CopyContent(); };
            preview.SelectionChanged += delegate { UpdateCopyTools(); };
            preview.Resize += delegate { if(currentFlow!=null && !showOriginalLayout) {flowResize.Stop();flowResize.Start();} };
            flowResize.Tick += delegate {flowResize.Stop();if(currentFlow!=null && !showOriginalLayout) RenderFlow(false);};
            picture.SelectionChanged += delegate { UpdateCopyTools(); };
            copyImage = ActionButton("复制图片"); copyImage.SetBounds(224, 0, 100, 32); copyImage.Enabled = false;
            copyImage.Click += delegate { CopyImage(); };
            hexToggle=ActionButton("查看十六进制");hexToggle.Size=new Size(112,32);hexToggle.Visible=false;
            hexToggle.Click+=delegate{hexExpanded=!hexExpanded;SetPreviewText(hexExpanded?fallbackText:previewNotice,hexExpanded);UpdateCopyTools();};
            var findButton = ActionButton("查找 Ctrl+F"); findButton.Name = "findButton"; findButton.Size = new Size(106,32); findButton.Click += delegate { ShowFind(); };
            readingTools.Controls.AddRange(new Control[]{selectText,copyContent,copyImage,findButton,hexToggle});
            sheet.Controls.Add(pageViewport); sheet.Controls.Add(preview); sheet.Controls.Add(navigation); sheet.Controls.Add(zoomTools); sheet.Controls.Add(readingTools); sheet.Controls.Add(findBar); sheet.Controls.Add(cacheBanner);
            workspace.Controls.Add(sheet); workspace.Controls.Add(inspector); workspace.Controls.Add(heading);
            Controls.Add(workspace); Controls.Add(sidebar);
            KeyPreview=true;
            KeyDown += delegate(object sender,KeyEventArgs e) { if(e.KeyCode==Keys.Space && picture.Visible && !details.ContainsFocus && !findInput.ContainsFocus && !pageNumber.ContainsFocus) { picture.SetPanKey(true); e.SuppressKeyPress=true; } };
            KeyUp += delegate(object sender,KeyEventArgs e) { if(e.KeyCode==Keys.Space) picture.SetPanKey(false); };
            Deactivate += delegate { picture.CancelPan(); };
            open.Click += delegate { ChooseFile(); };
            Shown += delegate { preview.Select(0, 0); open.Focus(); };
            details.Text = "格式、内容识别与扩展名比较将在打开文件后显示。";
            if (!String.IsNullOrEmpty(file)) Shown += delegate { LoadFile(file); };
        }
        protected override void Dispose(bool disposing) {
            if (disposing && !IsDisposed) {
                closing = true; generation++; retryTimer.Stop(); retryTimer.Dispose(); flowResize.Stop(); flowResize.Dispose(); imageTip.Dispose();
                pageJobs.Clear();pageJobOrder.Clear();
                Image image = picture.Image;
                base.Dispose(true);
                if (image != null) image.Dispose();
                readingFont.Dispose(); columnsFont.Dispose();
            } else base.Dispose(disposing);
        }
        protected override void OnFormClosing(FormClosingEventArgs e) {
            closing = true; generation++; retryTimer.Stop(); flowResize.Stop();
            base.OnFormClosing(e);
            if (e.Cancel) closing = false;
        }
        [System.Runtime.InteropServices.DllImport("shlwapi.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
        static extern int StrCmpLogicalW(string a,string b);
        [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential, CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
        struct OpenAsInfo { public string File, Class; public uint Flags; }
        [System.Runtime.InteropServices.DllImport("shell32.dll", ExactSpelling=true, CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
        static extern int SHOpenWithDialog(IntPtr owner, ref OpenAsInfo info);
        static int CompareFiles(string a,string b) {int order=StrCmpLogicalW(Path.GetFileName(a),Path.GetFileName(b));return order!=0?order:StringComparer.OrdinalIgnoreCase.Compare(a,b);}
        static bool IsSourceFile(string path) {
            try {var attrs=File.GetAttributes(path);return (attrs&(FileAttributes.Directory|FileAttributes.Device|FileAttributes.ReparsePoint))==0;}
            catch(IOException){return false;}catch(UnauthorizedAccessException){return false;}catch(ArgumentException){return false;}
        }
        void UpdateFileNavigation() {
            directoryFiles.Clear();previousFile.Enabled=nextFile.Enabled=false;filePosition.Text="";
            openDefault.Enabled=openWith.Enabled=locateSource.Enabled=!String.IsNullOrEmpty(currentPath)&&IsSourceFile(currentPath);
            if(String.IsNullOrEmpty(currentPath))return;
            try {
                foreach(string file in Directory.EnumerateFiles(Path.GetDirectoryName(currentPath)))if(IsSourceFile(file))directoryFiles.Add(file);
                directoryFiles.Sort(CompareFiles);
                int index=directoryFiles.FindIndex(delegate(string p){return String.Equals(p,currentPath,StringComparison.OrdinalIgnoreCase);});
                filePosition.Text=index>=0?(index+1)+" / "+directoryFiles.Count+" 个文件":"当前文件不在目录中";
                previousFile.Enabled=index>0;nextFile.Enabled=index>=0&&index+1<directoryFiles.Count;
            }catch(IOException){filePosition.Text="目录暂时无法读取";}catch(UnauthorizedAccessException){filePosition.Text="没有目录读取权限";}
        }
        void NavigateFile(int direction) {
            if(direction!=-1 && direction!=1)return;
            UpdateFileNavigation();int index=directoryFiles.FindIndex(delegate(string p){return String.Equals(p,currentPath,StringComparison.OrdinalIgnoreCase);});
            int target=index+direction;if(index<0||target<0||target>=directoryFiles.Count)return;
            LoadFile(directoryFiles[target]);
        }
        ProcessStartInfo SourceAction(bool locate) {
            if(String.IsNullOrEmpty(currentPath)||!IsSourceFile(currentPath))throw new IOException("源文件不存在或无法访问，请重新选择文件。");
            return locate ? new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"explorer.exe"),"/select,\""+currentPath+"\""){UseShellExecute=true} : new ProcessStartInfo(currentPath){UseShellExecute=true,WorkingDirectory=Path.GetDirectoryName(currentPath)};
        }
        void OpenImagePreview() {
            if (closing || !picture.Visible || picture.Image == null) return;
            picture.CancelPan();
            ImagePreviewWindow window = null;
            try {
                window = new ImagePreviewWindow(picture.Image, documentTitle.Text, currentPageResult != null && currentPageResult.ContainsKey("text_spans") ? currentPageResult["text_spans"] : null, pageText);
                window.Icon = Icon;
                window.Show(this);
            } catch (OutOfMemoryException) {
                if (window != null) window.Dispose();
                documentMeta.Text = "内存不足，无法打开独立预览；请关闭其它预览窗口后重试。";
            } catch (System.Runtime.InteropServices.ExternalException) {
                if (window != null) window.Dispose();
                documentMeta.Text = "图片预览暂时无法打开，请重新打开文件后重试。";
            }
        }
        void OpenSource(bool locate, bool chooseApp=false) {
            try {
                var start=SourceAction(locate);
                if(chooseApp) {
                    var info=new OpenAsInfo {File=start.FileName,Flags=0x00000004}; // OAIF_EXEC opens with the selected application.
                    int result=SHOpenWithDialog(Handle,ref info);
                    if(result<0 && result!=unchecked((int)0x800704C7))System.Runtime.InteropServices.Marshal.ThrowExceptionForHR(result);
                } else using(var process=Process.Start(start)) {}
            }
            catch(System.ComponentModel.Win32Exception e){documentMeta.Text="系统打开失败："+e.Message;}
            catch(System.Runtime.InteropServices.ExternalException e){documentMeta.Text="打开方式失败："+e.Message;}
            catch(IOException e){documentMeta.Text=e.Message;UpdateFileNavigation();}
            catch(UnauthorizedAccessException e){documentMeta.Text="无法访问源文件："+e.Message;}
        }
        void UpdatePageNavigation() {
            pageNumber.Enabled=jumpPage.Enabled=pageCount>0&&!loadingPage;
            pageNumber.Text=pageCount>0?(currentPage+1).ToString():"";pageLabel.Text="/ "+pageCount+" 页";
        }
        bool JumpToPage() {
            int number;if(loadingPage)return false;
            if(!Int32.TryParse(pageNumber.Text,out number)||number<1||number>pageCount){documentMeta.Text="页码需为 1 至 "+pageCount+" 的整数。";return false;}
            documentMeta.Text=number-1==currentPage?"当前为第 "+number+" / "+pageCount+" 页。":"正在跳转到第 "+number+" 页…";
            if(number-1!=currentPage)RequestPage(number-1);return true;
        }
        void ShowFind() {findBar.Visible=true;ActiveControl=findInput;findInput.Focus();findInput.SelectAll();}
        void HideFind() {findBar.Visible=false;if(picture.Visible)picture.Focus();else preview.Focus();}
        void ResetFind() {findSource="";findNeedle="";findMatches.Clear();findIndex=-1;findStatus.Text=pageCount>0?"当前页":"当前文本";}
        bool FindMatch(int direction) {
            if(loadingPage){findStatus.Text="页面加载中…";return false;}
            string text=picture.Visible?picture.SearchableText:preview.Text,needle=findInput.Text;
            if(String.IsNullOrWhiteSpace(needle)){picture.ClearSelection();preview.Select(preview.SelectionStart,0);findStatus.Text="请输入关键词";return false;}
            if(text!=findSource || needle!=findNeedle) {
                findSource=text;findNeedle=needle;findIndex=-1;findMatches.Clear();int offset=0,index;
                while(findMatches.Count<10000&&(index=text.IndexOf(needle,offset,StringComparison.OrdinalIgnoreCase))>=0){findMatches.Add(index);offset=index+needle.Length;}
                findTruncated=findMatches.Count==10000&&text.IndexOf(needle,offset,StringComparison.OrdinalIgnoreCase)>=0;
            }
            if(findMatches.Count==0){picture.ClearSelection();preview.Select(preview.SelectionStart,0);findStatus.Text=text.Length==0?"暂无可查找文字":pageCount>0?"当前页未找到":"当前文本未找到";return false;}
            findIndex=findIndex<0?(direction<0?findMatches.Count-1:0):(findIndex+(direction<0?-1:1)+findMatches.Count)%findMatches.Count;
            int start=findMatches[findIndex];
            if(picture.Visible) {
                picture.SelectTextRange(start,needle.Length);RectangleF box=picture.SelectionBounds;
                Point scroll=pageViewport.AutoScrollPosition;
                pageViewport.AutoScrollPosition=new Point(Math.Max(0,-scroll.X+(int)(picture.Left+box.Left+box.Width/2)-pageViewport.ClientSize.Width/2),Math.Max(0,-scroll.Y+(int)(picture.Top+box.Top+box.Height/2)-pageViewport.ClientSize.Height/2));
            }else{preview.Select(start,needle.Length);preview.ScrollToCaret();}
            findStatus.Text=(pageCount>0?"当前页 ":"当前文本 ")+(findIndex+1)+" / "+findMatches.Count+(findTruncated?"+":"");return true;
        }
        void ChooseFile() {
            using (OpenFileDialog dialog = new OpenFileDialog()) if (dialog.ShowDialog(this) == DialogResult.OK) LoadFile(dialog.FileName);
        }
        string DiagnosticText() {
            return "文件：" + currentPath + "\r\n" + details.Text + "\r\n" + documentMeta.Text + (cacheBanner.Visible ? "\r\n" + cacheBanner.Text : "");
        }
        void CopyDiagnostics() {
            if (String.IsNullOrEmpty(currentPath)) return;
            try { Clipboard.SetText(DiagnosticText()); documentMeta.Text = "诊断信息已复制。"; }
            catch (System.Runtime.InteropServices.ExternalException) { documentMeta.Text = "剪贴板被占用，请稍后重试。"; }
        }
        protected override void OnMouseWheel(MouseEventArgs e) {
            Point point=pageViewport.PointToClient(PointToScreen(e.Location));
            if(pageViewport.Visible&&picture.Image!=null&&pageViewport.ClientRectangle.Contains(point)){
                var handled=e as HandledMouseEventArgs;if(handled!=null)handled.Handled=true;
                ReadPageWheel(e.Delta,ModifierKeys,point);return;
            }
            base.OnMouseWheel(e);
        }
        protected override bool ProcessCmdKey(ref Message msg, Keys keyData) {
            if(keyData==(Keys.Alt|Keys.Left)){NavigateFile(-1);return true;}
            if(keyData==(Keys.Alt|Keys.Right)){NavigateFile(1);return true;}
            if(keyData==(Keys.Control|Keys.F)){ShowFind();return true;}
            if(keyData==Keys.F3 || keyData==(Keys.Shift|Keys.F3)){if(String.IsNullOrWhiteSpace(findInput.Text))ShowFind();else{findBar.Visible=true;FindMatch(keyData==Keys.F3?1:-1);}return true;}
            if(keyData==Keys.Escape && findBar.Visible){HideFind();return true;}
            if((findInput.ContainsFocus || pageNumber.ContainsFocus) && (keyData==(Keys.Control|Keys.C)||keyData==(Keys.Control|Keys.A)))return base.ProcessCmdKey(ref msg,keyData);
            if (keyData == (Keys.Control | Keys.Shift | Keys.C)) { CopyDiagnostics(); return true; }
            if (details.ContainsFocus && (keyData == (Keys.Control | Keys.C) || keyData == (Keys.Control | Keys.A))) return base.ProcessCmdKey(ref msg,keyData);
            if (picture.Visible && picture.Image != null) {
                Point center = new Point(pageViewport.ClientSize.Width/2, pageViewport.ClientSize.Height/2);
                if (keyData == (Keys.Control | Keys.Add) || keyData == (Keys.Control | Keys.Oemplus) || keyData == (Keys.Control | Keys.Shift | Keys.Oemplus)) { ZoomPage(pageZoom*1.25, center); return true; }
                if (keyData == (Keys.Control | Keys.Subtract) || keyData == (Keys.Control | Keys.OemMinus)) { ZoomPage(pageZoom/1.25, center); return true; }
                if (keyData == (Keys.Control | Keys.D0)) { fitWidth=false; fitPage=true; ResetViewPosition(); LayoutPageImage(); return true; }
            }
            if (keyData == (Keys.Control | Keys.O)) { ChooseFile(); return true; }
            if (keyData == (Keys.Control | Keys.C) && picture.Visible) { if (copyContent.Enabled) CopyContent(); else CopyImage(); return true; }
            if (keyData == (Keys.Control | Keys.A) && picture.Visible) { picture.SelectAllText(); return true; }
            if (keyData == Keys.Escape && picture.Visible && picture.HasSelection) { picture.ClearSelection(); return true; }
            return base.ProcessCmdKey(ref msg, keyData);
        }
        void SetPreviewText(string text, bool fixedColumns) {
            bool tabular = text.IndexOf('\t') >= 0;
            preview.WordWrap = !fixedColumns;
            preview.ScrollBars = fixedColumns ? RichTextBoxScrollBars.Both : RichTextBoxScrollBars.Vertical;
            preview.Font = fixedColumns ? columnsFont : readingFont;
            preview.Text = text;
            preview.SelectAll();
            preview.SelectionAlignment = HorizontalAlignment.Left;
            preview.SelectionIndent = preview.SelectionHangingIndent = preview.SelectionRightIndent = 0;
            if (tabular && !fixedColumns) {
                int[] widths = new int[12];
                using (var rows = new StringReader(text)) {
                    string row; int count = 0;
                    // Sample visible-size tables; avoid measuring an entire multi-megabyte file on the UI thread.
                    while (count++ < 200 && (row = rows.ReadLine()) != null) {
                        string[] cells = row.Split('\t');
                        if (cells.Length < 2) continue;
                        for (int i=0; i<Math.Min(widths.Length,cells.Length); i++)
                            widths[i] = Math.Max(widths[i],Math.Min(320,TextRenderer.MeasureText(cells[i].Length > 128 ? cells[i].Substring(0,128) : cells[i],preview.Font,new Size(Int32.MaxValue,Int32.MaxValue),TextFormatFlags.NoPadding | TextFormatFlags.SingleLine).Width+24));
                    }
                }
                int[] tabs = new int[widths.Length]; int position = 0;
                for (int i=0; i<tabs.Length; i++) { position += Math.Max(64,widths[i]); tabs[i]=position; }
                preview.SelectionTabs = tabs;
            } else preview.SelectionTabs = new int[0];
            preview.Select(0,0);
        }
        void ShowPreviewNotice(string message) {
            if(sourceIsText||picture.Image!=null)return;
            previewNotice=message;hexExpanded=false;hexAvailable=fallbackFixed&&!String.IsNullOrEmpty(fallbackText);
            SetPreviewText(message,false);UpdateCopyTools();
        }
        string ContentToCopy() {
            if(picture.Image==null&&!sourceIsText&&fallbackFixed&&!hexExpanded)return "";
            if(preview.Visible && currentFlow!=null) return (preview.SelectionLength>0?preview.SelectedText:preview.Text).Replace("\ufffc", "");
            if (picture.Visible && picture.HasSelection) return picture.SelectedText;
            if (picture.Image != null) return preview.Visible && preview.SelectionLength > 0 ? preview.SelectedText : (String.IsNullOrWhiteSpace(pageText) ? "" : pageText);
            return preview.SelectionLength > 0 ? preview.SelectedText : preview.Text;
        }
        void UpdateCopyTools() {
            if(hexToggle!=null){hexToggle.Visible=hexAvailable&&!loadingPage&&!sourceIsText&&picture.Image==null;hexToggle.Text=hexExpanded?"隐藏十六进制":"查看十六进制";}
            selectText.Enabled = picture.Image != null && !String.IsNullOrWhiteSpace(pageText);
            copyImage.Enabled = picture.Image != null;
            copyContent.Enabled = !String.IsNullOrEmpty(ContentToCopy());
            copyContent.Text = (picture.Visible && picture.HasSelection) || (preview.Visible && preview.SelectionLength>0) ? "复制选中" : picture.Image != null ? (pageCount > 0 ? "复制本页" : "复制图片文字") : "复制内容";
        }
        void RenderFlow(bool force) {
            if(currentFlow==null || (!force && flowWidth==preview.Width))return;
            int start=preview.SelectionStart,length=preview.SelectionLength;
            preview.WordWrap=true;preview.ScrollBars=RichTextBoxScrollBars.Vertical;preview.Font=readingFont;preview.RightMargin=0;
            int width;using(var graphics=preview.CreateGraphics())width=(int)(Math.Max(120,preview.Width-SystemInformation.VerticalScrollBarWidth-14)*1440/graphics.DpiX);
            preview.Rtf=currentFlow.Build(width);
            flowWidth=preview.Width;
            start=Math.Min(start,preview.TextLength);preview.Select(start,Math.Min(length,preview.TextLength-start));
        }
        void LayoutPageImage() {
            if (closing || Disposing || IsDisposed || pageViewport.Disposing || pageViewport.IsDisposed || picture.Disposing || picture.IsDisposed || layingOutPage || picture.Image == null || !pageViewport.Visible) return;
            layingOutPage = true;
            try {
                if(pageViewport.Continuous){
                    Size reference=pageViewport.ReferenceSize;int width=pageViewport.ClientSize.Width+(pageViewport.VerticalScroll.Visible?SystemInformation.VerticalScrollBarWidth:0)-SystemInformation.VerticalScrollBarWidth-26;
                    if(fitPage)pageZoom=Math.Min((double)Math.Max(1,width)/reference.Width,(double)Math.Max(1,pageViewport.ClientSize.Height-2)/reference.Height);
                    if(fitWidth)pageZoom=(double)Math.Max(1,width)/pageViewport.MaxPageWidth;
                    pageViewport.LayoutPages(pageZoom,picture);zoomLabel.Text=Math.Round(pageZoom*100)+"%"+(fitPage?" · 适应":fitWidth?" · 宽度":"");return;
                }
                if (fitPage) {
                    pageViewport.AutoScrollPosition = Point.Empty;
                    pageViewport.AutoScrollMinSize = Size.Empty;
                    // Include space occupied by old scrollbars when returning to fit mode.
                    int width = pageViewport.ClientSize.Width + (pageViewport.VerticalScroll.Visible ? SystemInformation.VerticalScrollBarWidth : 0);
                    int height = pageViewport.ClientSize.Height + (pageViewport.HorizontalScroll.Visible ? SystemInformation.HorizontalScrollBarHeight : 0);
                    pageZoom = Math.Min((double)Math.Max(1,width-2)/picture.Image.Width, (double)Math.Max(1,height-2)/picture.Image.Height);
                }
                if(fitWidth) {
                    int available=pageViewport.ClientSize.Width+(pageViewport.VerticalScroll.Visible?SystemInformation.VerticalScrollBarWidth:0);
                    int height=pageViewport.ClientSize.Height+(pageViewport.HorizontalScroll.Visible?SystemInformation.HorizontalScrollBarHeight:0);
                    double zoom=(double)Math.Max(1,available-2)/picture.Image.Width;
                    if(picture.Image.Height*zoom>height)available-=SystemInformation.VerticalScrollBarWidth;
                    pageZoom=(double)Math.Max(1,available-2)/picture.Image.Width;
                }
                Size size = new Size(Math.Max(1,(int)Math.Round(picture.Image.Width*pageZoom)), Math.Max(1,(int)Math.Round(picture.Image.Height*pageZoom)));
                pageViewport.AutoScrollMinSize = size;
                picture.Size = size;
                Point scroll = pageViewport.AutoScrollPosition;
                picture.Location = new Point(Math.Max(0,(pageViewport.ClientSize.Width-size.Width)/2)+scroll.X,
                                             Math.Max(0,(pageViewport.ClientSize.Height-size.Height)/2)+scroll.Y);
                zoomLabel.Text = Math.Round(pageZoom*100) + "%" + (fitPage ? " · 适应" : fitWidth ? " · 宽度" : "");
            } finally { layingOutPage = false; }
        }
        void ZoomPage(double zoom, Point anchor) {
            if (picture.Image == null) return;
            picture.CancelPan();
            if(pageViewport.Continuous){int index=pageViewport.PageAt(-pageViewport.AutoScrollPosition.Y+anchor.Y);Rectangle old=pageViewport.PageBounds(index);double px=(double)(anchor.X-old.Left)/Math.Max(1,old.Width),py=(double)(anchor.Y-old.Top)/Math.Max(1,old.Height);fitWidth=fitPage=false;pageZoom=Math.Max(.1,Math.Min(4,zoom));LayoutPageImage();Rectangle updated=pageViewport.PageBounds(index);Point scroll=pageViewport.AutoScrollPosition;pageViewport.AutoScrollPosition=new Point(Math.Max(0,-scroll.X+updated.Left+(int)(px*updated.Width)-anchor.X),Math.Max(0,-scroll.Y+updated.Top+(int)(py*updated.Height)-anchor.Y));pageViewport.Moved(picture);return;}
            double x = (double)(anchor.X-picture.Left)/Math.Max(1,picture.Width);
            double y = (double)(anchor.Y-picture.Top)/Math.Max(1,picture.Height);
            fitWidth=false; fitPage = false; pageZoom = Math.Max(.1,Math.Min(4,zoom));
            pageViewport.AutoScrollPosition = Point.Empty;
            LayoutPageImage();
            pageViewport.AutoScrollPosition = new Point(Math.Max(0,(int)Math.Round(x*picture.Width-anchor.X)),Math.Max(0,(int)Math.Round(y*picture.Height-anchor.Y)));
        }
        void ResetPageWheel(){wheelPixels=0;}
        void ReadPageWheel(int delta,Keys modifiers,Point anchor){
            if(delta==0||closing||picture.Image==null||!pageViewport.Visible)return;
            if((modifiers&Keys.Control)!=0){wheelPixels=0;ZoomPage(pageZoom*(delta>0?1.25:.8),anchor);return;}
            if((loadingPage&&!pageViewport.Continuous)||picture.Capture)return;
            int lines=SystemInformation.MouseWheelScrollLines;if(lines==0)return;
            bool horizontal=(modifiers&Keys.Shift)!=0;int x=-pageViewport.AutoScrollPosition.X,y=-pageViewport.AutoScrollPosition.Y;
            double amount=-delta/120.0*(lines<0?Math.Max(1,(horizontal?pageViewport.ClientSize.Width:pageViewport.ClientSize.Height)-32):lines*Math.Max(16,Font.Height));if(wheelPixels*amount<0)wheelPixels=0;wheelPixels+=amount;int pixels=(int)wheelPixels;wheelPixels-=pixels;
            int maxX=Math.Max(0,pageViewport.DisplayRectangle.Width-pageViewport.ClientSize.Width),maxY=Math.Max(0,pageViewport.DisplayRectangle.Height-pageViewport.ClientSize.Height);
            pageViewport.AutoScrollPosition=new Point(Math.Max(0,Math.Min(maxX,x+(horizontal?pixels:0))),Math.Max(0,Math.Min(maxY,y+(horizontal?0:pixels))));pageViewport.Moved(picture);
        }
        void ResetViewPosition(){if(pageViewport.Continuous)pageViewport.ScrollToPage(currentPage,picture);else pageViewport.AutoScrollPosition=Point.Empty;}
        void ApplyPageView() {
            ResetFind();
            bool responsive=!showOriginalLayout && currentFlow!=null && currentFlow.HasContent && !String.IsNullOrWhiteSpace(pageText);
            if(responsive){pageViewport.ResetDocument();RenderFlow(true);}
            else if(pageCount>1&&picture.Image!=null){bool first=pageViewport.Configure(pageCount,picture.Image.Size);pageViewport.ActivePage=currentPage;if(currentPageResult!=null)pageViewport.StorePage(currentPage,currentPageResult,picture.Image);if(first)pageViewport.ScrollToPage(currentPage,picture);}
            preview.Visible=responsive;pageViewport.Visible=!responsive;picture.Visible=!responsive;zoomTools.Visible=!responsive;
            if(pageViewport.Continuous&&!showingCached&&PreviewVersion(currentPath)==pageJobsVersion){
                for(int index=Math.Max(0,currentPage-1);index<=Math.Min(pageCount-1,currentPage+1);index++){
                    PreviewJob job;if(index==currentPage||!pageJobs.TryGetValue(index,out job)||!job.Work.IsCompleted||job.Work.IsFaulted||job.Work.IsCanceled||job.Work.Result.ContainsKey("error"))continue;
                    var result=job.Work.Result;if(!result.ContainsKey("preview")||String.IsNullOrEmpty(Convert.ToString(result["preview"])))continue;
                    using(var stream=new MemoryStream(Convert.FromBase64String(Convert.ToString(result["preview"]))))using(var image=Image.FromStream(stream))pageViewport.StorePage(index,result,image);
                }
            }
            LayoutPageImage();
            if(pageViewport.Continuous)pageViewport.TrimPages();
            selectText.Text=showOriginalLayout ? "自适应预览" : "原始版式";
            UpdateCopyTools();
        }
        void CopyImage() {
            if (picture.Image == null) return;
            try { Clipboard.SetImage(picture.Image); documentMeta.Text = "已复制图片"; }
            catch (System.Runtime.InteropServices.ExternalException) { documentMeta.Text = "剪贴板被占用，请稍后重试。"; }
        }
        void CopyContent() {
            if (!copyContent.Enabled) return;
            try {
                string text = ContentToCopy();
                if (!String.IsNullOrEmpty(text)) { Clipboard.SetText(text); documentMeta.Text = "已复制" + (pageCount > 0 ? "本页文字" : picture.Image!=null?"图片文字":"预览内容"); }
            } catch (System.Runtime.InteropServices.ExternalException) { documentMeta.Text = "剪贴板被占用，请稍后重试。"; }
        }
        void UpdateDocument(string path, long length, byte[] data) {
            documentTitle.Text = Path.GetFileName(path);
            documentMeta.Text = "文件阅读  ·  " + File.GetLastWriteTime(path).ToString("yyyy.MM.dd HH:mm") + "  ·  只读";
            fileStats.Text = length.ToString("N0") + " 字节  /  " + data.Length.ToString("N0") + " 字节采样";
            chart.SetData(data);
            recentPaths.RemoveAll(delegate(string p) { return String.Equals(p, path, StringComparison.OrdinalIgnoreCase); });
            recentPaths.Insert(0, path); if (recentPaths.Count > 8) recentPaths.RemoveAt(8);
            while (recentFiles.Controls.Count > 0) recentFiles.Controls[0].Dispose();
            foreach (string p in recentPaths) {
                string target = p; var item = ActionButton(Path.GetFileName(p)); item.Width = 140; item.Height = 36;
                item.AutoEllipsis = true; item.TextAlign = ContentAlignment.MiddleLeft;
                if (p == path) { item.BackColor = Color.Black; item.ForeColor = Color.White; item.FlatAppearance.MouseOverBackColor = Color.Black; item.FlatAppearance.MouseDownBackColor = Color.Black; }
                item.Click += delegate { LoadFile(target); }; recentFiles.Controls.Add(item);
            }
        }
        void SetPanMode(bool enabled){
            picture.PanMode=enabled;if(panToggle==null)return;
            panToggle.BackColor=enabled?Color.Black:Color.White;panToggle.ForeColor=enabled?Color.White:Color.Black;
            panToggle.FlatAppearance.MouseOverBackColor=panToggle.BackColor;panToggle.FlatAppearance.MouseDownBackColor=panToggle.BackColor;
        }
        void LoadFile(string path) {
            SetPanMode(false);
            pageJobs.Clear();pageJobOrder.Clear();pageJobsVersion=null;
            retryTimer.Stop(); retryAttempts = 0;
            LoadFileAttempt(path,0);
            UpdateFileNavigation();
        }
        void RequestPage(int page) {
            if(page<0 || page>=pageCount)return;
            if(pageViewport.Continuous)pageViewport.ScrollToPage(page,picture);
            ResetPageWheel();
            ResetFind();
            retryTimer.Stop(); retryAttempts = 0; showingCached = false; cacheBanner.Visible = false;
            StartWorker(page);
        }
        void LoadFileAttempt(string path, int page) {
            ResetPageWheel();documentEpoch++;pageViewport.ResetDocument();currentPageResult=null;requestedPage=-1;
            retryTimer.Stop(); showingCached = false; cacheBanner.Visible = false;
            try { path = Path.GetFullPath(path); } catch (ArgumentException e) { whenAllowed(e); return; }
            sourceIsText = false; fallbackText = "";fallbackFixed=false;hexAvailable=hexExpanded=false;hexToggle.Visible=false; loadingPage=false;
            flowResize.Stop(); currentFlow=null; flowWidth=-1;
            fitWidth=false; fitPage=true; pageZoom=1; pageViewport.AutoScrollPosition=Point.Empty; pageViewport.Visible=false; zoomTools.Visible=false;
            picture.SetTextLayer(null);
            pageText = ""; showOriginalLayout = true; selectText.Text = "自适应预览"; selectText.Enabled = false; copyContent.Enabled = false; copyImage.Enabled = false;
            generation++; currentPath = path; currentPage = page; pageCount = 0; navigation.Visible = false;ResetFind();UpdatePageNavigation();
            picture.Visible = false; if (picture.Image != null) { picture.Image.Dispose(); picture.Image = null; }
            preview.Visible = true; SetPreviewText("正在读取文件，请稍候…",false); chart.SetData(new byte[0]); fileStats.Text = "正在读取…"; details.Text = "正在读取…"; documentMeta.Text = "正在生成预览并识别文字，首次转换可能需要一些时间…"; Refresh();
            try {
                FileAttributes attrs = File.GetAttributes(path);
                if ((attrs & (FileAttributes.Directory | FileAttributes.Device | FileAttributes.ReparsePoint)) != 0) throw new IOException("仅支持普通文件，不支持目录或链接。");
                byte[] data; long length;
                using (FileStream stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)) {
                    length = stream.Length;
                    int count = (int)Math.Min(length, Limit + 1L);
                    data = new byte[count]; int n = 0, read;
                    while (n < count && (read = stream.Read(data, n, count - n)) > 0) n += read;
                    if (n != count) throw new IOException("文件读取期间发生变化。");
                    if (stream.Length != length) throw new IOException("文件读取期间发生变化。");
                }
                UpdateDocument(path, length, data);
                bool complete = length <= Limit;
                Detection result = Detector.Identify(data, complete);
                details.Text = "扩展名：" + (Path.GetExtension(path) == "" ? "（无）" : Path.GetExtension(path)) +
                    "\r\n内容识别：" + result.Name + "\r\nMIME：" + result.Mime + "\r\n比较：" + Detector.Match(result, Path.GetExtension(path)) + "";
                if (result.Text) {
                    string s = new UTF8Encoding(false,true).GetString(data);
                    if (s.Length > 0 && s[0] == '\ufeff') s = s.Substring(1);
                    string[] lines = s.Split('\n');
                    if (lines.Length > 100000) { s = String.Join("\n", lines, 0, 100000) + "\r\n[已截断：最多 100,000 行]"; }
                    SetPreviewText(s.Replace("\r\n","\n").Replace("\n","\r\n"), false);
                } else {
                    int n = Math.Min(data.Length, 65536); StringBuilder hex = new StringBuilder();
                    for (int i = 0; i < n; i += 16) {
                        hex.Append(i.ToString("X8")).Append("  ");
                        for (int j = 0; j < 16; j++) hex.Append(i+j < n ? data[i+j].ToString("X2") + " " : "   ");
                        hex.Append(" ");
                        for (int j = 0; j < 16 && i+j < n; j++) { byte c = data[i+j]; hex.Append(c >= 32 && c <= 126 ? (char)c : '.'); }
                        hex.AppendLine();
                    }
                    if (length > n) hex.AppendLine("[仅显示前 64 KiB]");
                    fallbackText=hex.ToString();fallbackFixed=true;
                    SetPreviewText("正在生成页面预览，请稍候…",false);
                }
                sourceIsText = result.Text;
                if(sourceIsText){fallbackText=preview.Text;fallbackFixed=!preview.WordWrap;}
                UpdateCopyTools();
                if (sourceIsText) SavePreview(null,0);
                StartWorker(page);
            } catch (Exception e) {
                int code = e.HResult & 0xffff;
                if (e is IOException && (code == 32 || code == 33)) HandleLocked(page);
                else whenAllowed(e);
            }
        }
        static string PreviewVersion(string file) {
            try {
                using(var stream=new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)){
                    var info=new FileInfo(file);
                    return Path.GetFullPath(file).ToUpperInvariant()+"|"+stream.Length+"|"+info.LastWriteTimeUtc.Ticks+"|"+info.CreationTimeUtc.Ticks;
                }
            }catch(IOException){return null;}catch(UnauthorizedAccessException){return null;}
        }
        PreviewJob GetPageJob(string python,string script,string file,int page) {
            string version=PreviewVersion(file);
            if(version!=pageJobsVersion){pageJobs.Clear();pageJobOrder.Clear();pageJobsVersion=version;pageViewport.ClearPageData();}
            PreviewJob job;
            if(version!=null&&pageJobs.TryGetValue(page,out job)){
                if(!job.Work.IsFaulted&&!job.Work.IsCanceled&&(!job.Work.IsCompleted||!job.Work.Result.ContainsKey("error"))){pageJobOrder.Remove(page);pageJobOrder.Add(page);return job;}
                if(job.Work.IsFaulted){var ignored=job.Work.Exception;}
                pageJobs.Remove(page);pageJobOrder.Remove(page);
            }
            job=new PreviewJob();
            job.Work=Task.Factory.StartNew(delegate{var result=RunWorker(python,script,file,page);job.RenderedUtc=DateTime.UtcNow.ToString("o");return result;});
            if(version!=null){
                pageJobs[page]=job;pageJobOrder.Add(page);
                while(pageJobOrder.Count>4){pageJobs.Remove(pageJobOrder[0]);pageJobOrder.RemoveAt(0);}
            }
            return job;
        }
        void PrefetchPage(string python,string script,string file,int page,int direction) {
            if(closing||pageCount<2||(pendingPrefetch!=null&&!pendingPrefetch.IsCompleted))return;
            int target=page+direction;if(target<0||target>=pageCount)target=page-direction;
            if(target<0||target>=pageCount||PreviewVersion(file)==null)return;
            var job=GetPageJob(python,script,file,target);
            string version=pageJobsVersion;int epoch=documentEpoch;
            pendingPrefetch=job.Work.ContinueWith(t=>{
                if(t.IsFaulted){var ignored=t.Exception;return;}
                if(t.IsCanceled||t.Result.ContainsKey("error")||closing||IsDisposed)return;
                try{BeginInvoke(new MethodInvoker(delegate{
                    if(closing||IsDisposed||file!=currentPath||epoch!=documentEpoch||version!=pageJobsVersion||!pageViewport.Continuous||showingCached)return;
                    var result=t.Result;if(!result.ContainsKey("preview")||String.IsNullOrEmpty(Convert.ToString(result["preview"])))return;
                    using(var stream=new MemoryStream(Convert.FromBase64String(Convert.ToString(result["preview"]))))using(var image=Image.FromStream(stream))pageViewport.StorePage(target,result,image);
                    LayoutPageImage();pageViewport.Moved(picture);
                }));}catch(InvalidOperationException){if(!closing&&!IsDisposed)throw;}
            },TaskScheduler.Default);
        }
        void StartWorker(int page) {
            loadingPage=true;hexAvailable=hexExpanded=false;hexToggle.Visible=false;pageNumber.Enabled=false;jumpPage.Enabled=false;
            requestedPage=page;
            int ticket = ++generation;
            string file = currentPath;
            int direction=page<currentPage?-1:1;
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string python = Environment.GetEnvironmentVariable("FILELENS_PYTHON");
            if (String.IsNullOrEmpty(python)) {
                string bundled = Path.Combine(baseDir, @"runtime\python.exe");
                python = File.Exists(bundled) ? bundled : Path.Combine(baseDir, @".venv\Scripts\python.exe");
            }
            string script = Path.Combine(baseDir, "worker.py");
            if (!File.Exists(python) || !File.Exists(script)) {
                loadingPage=false;
                details.Text += "\r\nMagika 和可视化预览不可用：请先运行 setup.ps1。";
                documentMeta.Text="缺少本地预览组件，请先运行 setup.ps1。";ShowPreviewNotice(documentMeta.Text);
                return;
            }
            picture.ClearSelection();
            previous.Enabled = false; next.Enabled = false; copyContent.Enabled = false; selectText.Enabled = false; copyImage.Enabled = false;
            var job=GetPageJob(python,script,file,page);
            job.Work.ContinueWith(task => {
                if (IsDisposed || Disposing || closing) return;
                try { BeginInvoke(new MethodInvoker(delegate {
                if (ticket != generation || closing || IsDisposed || Disposing) return;
                loadingPage=false;UpdatePageNavigation();
                previous.Enabled = currentPage > 0; next.Enabled = currentPage + 1 < pageCount;
                UpdateCopyTools();
                if (task.IsFaulted) { ResetPageWheel(); details.Text += "\r\n本地识别进程失败或超时。"; documentMeta.Text="本地识别进程失败或超时。";ShowPreviewNotice(documentMeta.Text);pageViewport.SetPageError(page,documentMeta.Text); return; }
                var r = task.Result;
                if (r.ContainsKey("error")) {
                    int code = r.ContainsKey("winerror") ? Convert.ToInt32(r["winerror"]) : 0;
                    bool retryable = code == 32 || code == 33;
                    if (!retryable && r.ContainsKey("detail") && Convert.ToString(r["detail"]) == "PermissionError") {
                        try { using(var probe = new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)) {} retryable = true; }
                        catch (IOException e) { int accessCode=e.HResult&0xffff; retryable=accessCode==32||accessCode==33; }
                        catch (UnauthorizedAccessException) {}
                    }
                    if (retryable) HandleLocked(page);
                    else {
                        ResetPageWheel();
                        string reason = r.ContainsKey("reason") ? Convert.ToString(r["reason"]) : "";
                        details.Text += "\r\n" + r["error"] + (reason.Length > 0 ? "\r\n原因：" + reason : "");
                        documentMeta.Text = Convert.ToString(r["error"]) + (reason.Length > 0 ? "\r\n" + reason : "");
                        ShowPreviewNotice(documentMeta.Text);pageViewport.SetPageError(page,documentMeta.Text);
                    }
                    return;
                }
                ApplyWorkerResult(r);
                if(picture.Image==null&&!sourceIsText)ShowPreviewNotice("此文件暂不支持正文预览。"+(r.ContainsKey("message")?"\r\n"+Convert.ToString(r["message"]):""));
                retryTimer.Stop(); showingCached = false; cacheBanner.Visible = false;
                bool visual = r.ContainsKey("preview") && !String.IsNullOrEmpty(Convert.ToString(r["preview"]));
                if (visual || r.ContainsKey("text_preview") || sourceIsText) SavePreviewAt(r,page,job.RenderedUtc);
                if(visual)PrefetchPage(python,script,file,page,direction);
                })); } catch (InvalidOperationException) {
                    if (!IsDisposed && !Disposing && !closing) throw;
                }
            }, TaskScheduler.Default);
        }
        void ApplyWorkerResult(Dictionary<string,object> r) {
            ResetFind();
            string file = currentPath;
                if (r.ContainsKey("label")) {
                    var ext = Path.GetExtension(file).TrimStart('.').ToLowerInvariant();
                    string compare = "无法比较";
                    if (ext.Length > 0 && r.ContainsKey("extensions")) {
                        compare = Detector.MatchExtensions(r["extensions"], ext);
                    }
                    details.Text = Convert.ToString(r["engine"]) + " 识别：" + r["description"] + " (" + r["label"] + ")    MIME：" + r["mime"] +
                        "\r\n扩展名：" + (ext.Length == 0 ? "（无）" : "." + ext) + "\r\n比较：" + compare + "    识别结果不代表文件安全。";
                }
                if (r.ContainsKey("message")) { details.Text += "\r\n" + r["message"]; documentMeta.Text = Convert.ToString(r["message"]); }
                if (r.ContainsKey("text_preview")) {
                    sourceIsText=true;hexAvailable=hexExpanded=false;
                    if (picture.Image != null) { picture.Image.Dispose(); picture.Image = null; }
                    flowResize.Stop(); currentFlow=null; flowWidth=-1;
                    pageCount = 0; pageText = ""; showOriginalLayout = false;UpdatePageNavigation();ResetFind(); selectText.Text = "原始版式";
                    SetPreviewText(Convert.ToString(r["text_preview"]).Replace("\r\n", "\n").Replace("\n", "\r\n"), false);
                    preview.Select(0, 0); preview.Visible = true; picture.Visible = false; pageViewport.Visible = false; zoomTools.Visible = false; navigation.Visible = false;
                    UpdateCopyTools();
                }
                if (r.ContainsKey("preview") && Convert.ToString(r["preview"]).Length > 0) {
                    hexAvailable=hexExpanded=false;
                    byte[] bytes = Convert.FromBase64String(Convert.ToString(r["preview"]));
                    using (var stream = new MemoryStream(bytes)) using (var img = Image.FromStream(stream)) {
                        var old = picture.Image; picture.Image = new Bitmap(img); if (old != null) old.Dispose();
                    }
                    preview.Visible = false; picture.Visible = true;
                    picture.SetTextLayer(r.ContainsKey("text_spans") ? r["text_spans"] : null);
                    currentPageResult=r;
                    currentPage = Convert.ToInt32(r["page"]); pageCount = Convert.ToInt32(r["pages"]);
                    navigation.Visible = pageCount > 0;
                    UpdatePageNavigation();
                    previous.Enabled = currentPage > 0; next.Enabled = currentPage + 1 < pageCount;
                    pageText = r.ContainsKey("page_text") ? Convert.ToString(r["page_text"]).Replace("\r\n", "\n").Replace("\n", "\r\n") : "";
                    currentFlow=r.ContainsKey("reflow_blocks") ? new ReflowDocument(r["reflow_blocks"],picture.Image) : null;
                    flowWidth=-1;
                    ApplyPageView();
                    if(pageViewport.Continuous)documentMeta.Text="原始版式 · 连续阅读 · 第 "+(currentPage+1)+" / "+pageCount+" 页"+(r.ContainsKey("message")?" · "+Convert.ToString(r["message"]):"");
                    if (r.ContainsKey("text_message")) documentMeta.Text=Convert.ToString(r["text_message"])+(r.ContainsKey("reflow_message")?"\r\n"+Convert.ToString(r["reflow_message"]):"");
                    else if (r.ContainsKey("reflow_message")) documentMeta.Text=Convert.ToString(r["reflow_message"]);
                    else if (pageCount > 0 && String.IsNullOrWhiteSpace(pageText)) documentMeta.Text = "本页没有可提取文字，可复制图片。";
                }
        }
        void SavePreview(Dictionary<string,object> result, int page) {SavePreviewAt(result,page,DateTime.UtcNow.ToString("o"));}
        void SavePreviewAt(Dictionary<string,object> result,int page,string renderedUtc) {
            if (showingCached) return;
            previewCache.Save(new CachedPreview { Path=currentPath, Page=page, SavedUtc=renderedUtc,
                Text=fallbackText, FixedColumns=fallbackFixed, Details=details.Text, Stats=fileStats.Text, Result=result });
        }
        void HandleLocked(int page) {
            pageViewport.ClearPageData();
            retryPage = page;
            bool loaded = false;
            var cached = previewCache.Get(currentPath,page);
            if (cached != null) {
                try {
                    fallbackText=cached.Text; fallbackFixed=cached.FixedColumns;
                    SetPreviewText(cached.FixedColumns&&cached.Result!=null?"正在恢复缓存预览，请稍候…":cached.Text,cached.FixedColumns&&cached.Result==null); details.Text=cached.Details; fileStats.Text=cached.Stats;
                    if (cached.Result != null) ApplyWorkerResult(cached.Result);
                    showingCached = true; loaded = true;
                    DateTime saved = DateTime.Parse(cached.SavedUtc,System.Globalization.CultureInfo.InvariantCulture,System.Globalization.DateTimeStyles.RoundtripKind);
                    cacheBanner.Text = "缓存预览 · " + saved.ToLocalTime().ToString("yyyy-MM-dd HH:mm:ss") + "（非当前内容）\r\n";
                } catch (ArgumentException) {} catch (InvalidOperationException) {} catch (FormatException) {} catch (KeyNotFoundException) {} catch (InvalidCastException) {} catch (OverflowException) {} catch (System.Runtime.InteropServices.ExternalException) {}
            }
            if (!loaded) {
                showingCached = false; currentFlow=null; flowWidth=-1; pageText="";pageCount=0;UpdatePageNavigation();
                var old=picture.Image; picture.Image=null; if(old!=null)old.Dispose();
                picture.SetTextLayer(null); picture.Visible=false; pageViewport.Visible=false; zoomTools.Visible=false; navigation.Visible=false; preview.Visible=true;
                SetPreviewText("文件被其它应用独占，此页没有可用缓存。",false);
                cacheBanner.Text = "文件被占用 · 无可用缓存\r\n";
            }
            documentTitle.Text=Path.GetFileName(currentPath);
            documentMeta.Text = loaded ? "正在显示上次成功预览，内容可能不是最新。" : "文件被占用，暂时无法生成预览。";
            details.Text += "\r\n文件被其它应用独占。";
            if (retryAttempts < MaxRetries) {
                cacheBanner.Text += "1 秒后自动重试（" + (retryAttempts+1) + "/" + MaxRetries + "）";
                retryTimer.Start();
            } else cacheBanner.Text += "已重试 " + MaxRetries + " 次，自动重试已停止。保存或释放文件后重新打开。";
            cacheBanner.Visible = true;
            previous.Enabled = pageCount>0 && currentPage>0; next.Enabled=pageCount>0 && currentPage+1<pageCount;
            UpdateCopyTools();
        }
        static Dictionary<string, object> RunWorker(string python, string script, string file, int page) {
            var serializer = new JavaScriptSerializer(); serializer.MaxJsonLength = 20 * 1024 * 1024;
            var start = new ProcessStartInfo(python, "\"" + script + "\"") {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true,
                RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            };
            // Explorer may inherit a legacy console code page; the JSON pipe is always UTF-8.
            start.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            start.EnvironmentVariables["PYTHONUTF8"] = "1";
            using (var process = Process.Start(start)) {
                var output = process.StandardOutput.ReadToEndAsync();
                var errors = process.StandardError.ReadToEndAsync();
                byte[] request = Encoding.UTF8.GetBytes(serializer.Serialize(new Dictionary<string, object> { { "path", file }, { "page", page } }));
                process.StandardInput.BaseStream.Write(request, 0, request.Length);
                process.StandardInput.Close();
                if (!process.WaitForExit(105000)) { process.Kill(); throw new TimeoutException(); }
                string json = output.Result; string ignored = errors.Result;
                if (process.ExitCode != 0 || json.Length > 20 * 1024 * 1024) throw new IOException("Worker failed");
                return serializer.Deserialize<Dictionary<string, object>>(json);
            }
        }
        void whenAllowed(Exception e) {
            if (!(e is IOException || e is UnauthorizedAccessException || e is ArgumentException || e is NotSupportedException || e is System.Security.SecurityException)) throw e;
            int code = e.HResult & 0xffff;
            details.Text = code == 32 || code == 33 ? "文件被其它应用独占，暂时无法读取。请在原应用中保存并关闭文件后重试。" : "无法读取文件：" + e.Message;
            ShowPreviewNotice(details.Text);
        }
    }
}
