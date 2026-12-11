using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace StudioDesktop
{
    internal static class ViewerApp
    {
        [STAThread]
        private static void Main() { new Application().Run(new ReviewWindow()); }
    }

    public sealed class ReviewWindow : Window
    {
        private readonly ReviewViewModel model = new ReviewViewModel();
        private readonly StackPanel rolls = new StackPanel();
        private readonly StackPanel holds = new StackPanel();
        private readonly TextBlock status;

        private static readonly Brush Ink = new SolidColorBrush(Color.FromRgb(22, 33, 51));
        private static readonly Brush Slate = new SolidColorBrush(Color.FromRgb(66, 83, 106));
        private static readonly Brush Paper = new SolidColorBrush(Color.FromRgb(241, 245, 249));
        private static readonly Brush Chip = new SolidColorBrush(Color.FromRgb(225, 235, 247));
        private static readonly Brush Amber = new SolidColorBrush(Color.FromRgb(255, 244, 213));

        public ReviewWindow()
        {
            Title = "Studio Rehearsal Viewer | Synthetic only";
            Width = 940;
            Height = 680;
            MinWidth = 420;
            MinHeight = 350;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            Background = Paper;
            Foreground = Ink;
            AllowDrop = true;
            PreviewDragOver += OnDragOver;
            PreviewDrop += OnDrop;
            NameScope.SetNameScope(this, new NameScope());

            var layout = new DockPanel { Margin = new Thickness(22) };
            var toolbar = new DockPanel { LastChildFill = true };
            var open = new Button
            {
                Content = "Open File...",
                Padding = new Thickness(14, 7, 14, 7),
                Margin = new Thickness(12, 0, 0, 0),
                VerticalAlignment = VerticalAlignment.Top
            };
            open.Click += OpenReview;
            DockPanel.SetDock(open, Dock.Right);
            toolbar.Children.Add(open);
            toolbar.Children.Add(Text("Studio rehearsal", 25, true));

            var header = new StackPanel();
            header.Children.Add(toolbar);
            header.Children.Add(Text("SYNTHETIC ONLY  |  Frame IDs are text, not photos or identity decisions.", 13, false));
            status = Text(model.Status, 14, false);
            status.Margin = new Thickness(0, 12, 0, 12);
            header.Children.Add(status);
            DockPanel.SetDock(header, Dock.Top);
            layout.Children.Add(header);

            var sections = new StackPanel();
            sections.Children.Add(Section("Roll rows", "Candidate frame IDs, in file order.", rolls, Brushes.White));
            sections.Children.Add(Section("Held frames", "Unassigned frame IDs and reasons.", holds, Amber));
            layout.Children.Add(new ScrollViewer
            {
                Content = sections,
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
                PanningMode = PanningMode.VerticalOnly
            });
            RegisterName("OpenReview", open);
            RegisterName("ReviewStatus", status);
            RegisterName("RollRows", rolls);
            RegisterName("HeldFrames", holds);
            Content = layout;
        }

        // Both interactive entry points and the no-window smoke share this load/render path.
        public bool LoadFiles(string[] paths)
        {
            bool loaded = model.LoadFiles(paths);
            rolls.Children.Clear();
            holds.Children.Clear();
            status.Text = model.Status;
            if (!loaded) return false;

            foreach (var roll in model.Data.Rows)
            {
                var row = new StackPanel();
                row.Children.Add(Text("Roll " + roll.Roll, 15, true));
                if (roll.Frames.Count == 0) row.Children.Add(Text("No assigned frames", 13, false));
                else
                {
                    var frames = new WrapPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 5, 0, 0) };
                    foreach (string id in roll.Frames)
                        frames.Children.Add(new Border
                        {
                            Background = Chip,
                            Padding = new Thickness(9, 4, 9, 4),
                            Margin = new Thickness(0, 0, 6, 4),
                            CornerRadius = new CornerRadius(4),
                            MaxWidth = 280,
                            Child = Text(id, 14, false)
                        });
                    row.Children.Add(frames);
                }
                rolls.Children.Add(Card(row, Paper));
            }
            foreach (var held in model.Data.Holds)
            {
                var item = new StackPanel();
                item.Children.Add(Text(held.Id, 14, true));
                item.Children.Add(Text(held.Reason, 13, false));
                holds.Children.Add(Card(item, Brushes.White));
            }
            if (model.Data.Rows.Count == 0) rolls.Children.Add(Text("No roll rows", 13, false));
            if (model.Data.Holds.Count == 0) holds.Children.Add(Text("No held frames", 13, false));
            return true;
        }

        private void OnDragOver(object sender, DragEventArgs e)
        {
            e.Handled = true;
            e.Effects = HasFileDrop(e.Data) ? e.AllowedEffects & DragDropEffects.Copy : DragDropEffects.None;
        }

        private void OnDrop(object sender, DragEventArgs e)
        {
            e.Handled = true;
            bool canCopy = (e.AllowedEffects & DragDropEffects.Copy) != 0;
            e.Effects = LoadDroppedData(canCopy ? e.Data : null) ? DragDropEffects.Copy : DragDropEffects.None;
        }

        public bool LoadDroppedData(IDataObject data)
        {
            string[] paths = null;
            try
            {
                if (HasFileDrop(data)) paths = data.GetData(DataFormats.FileDrop, false) as string[];
            }
            catch (COMException) { /* A broken OLE drop is treated as no file selection. */ }
            return LoadFiles(paths);
        }

        private static bool HasFileDrop(IDataObject data)
        {
            try { return data != null && data.GetDataPresent(DataFormats.FileDrop, false); }
            catch (COMException) { return false; }
        }

        private void OpenReview(object sender, RoutedEventArgs e)
        {
            // Do not invoke the Windows shell picker: it can enumerate network/cloud locations.
            var panel = new StackPanel { Margin = new Thickness(16) };
            panel.Children.Add(Text("Paste or type the full path to one local synthetic .json file.", 14, false));
            var input = new TextBox { Margin = new Thickness(0, 10, 0, 10), MaxLength = 261 };
            panel.Children.Add(input);
            var actions = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
            var accept = new Button { Content = "Open", IsDefault = true, MinWidth = 74, Margin = new Thickness(0, 0, 8, 0) };
            actions.Children.Add(accept);
            actions.Children.Add(new Button { Content = "Cancel", IsCancel = true, MinWidth = 74 });
            panel.Children.Add(actions);
            var dialog = new Window
            {
                Owner = this,
                Title = "Open File | Synthetic review",
                Content = panel,
                Width = 535,
                SizeToContent = SizeToContent.Height,
                ResizeMode = ResizeMode.NoResize,
                WindowStartupLocation = WindowStartupLocation.CenterOwner,
                ShowInTaskbar = false
            };
            dialog.Loaded += (s, args) => input.Focus();
            accept.Click += (s, args) => dialog.DialogResult = true;
            if (dialog.ShowDialog() == true)
            {
                string path = input.Text.Trim();
                if (path.Length >= 2 && path[0] == '"' && path[path.Length - 1] == '"') path = path.Substring(1, path.Length - 2);
                LoadFiles(new[] { path });
            }
        }

        private static TextBlock Text(string text, double size, bool bold)
        {
            return new TextBlock
            {
                Text = text,
                FontSize = size,
                FontWeight = bold ? FontWeights.SemiBold : FontWeights.Normal,
                Foreground = bold ? Ink : Slate,
                TextWrapping = TextWrapping.Wrap
            };
        }

        private static Border Section(string title, string note, StackPanel content, Brush background)
        {
            var section = new StackPanel();
            section.Children.Add(Text(title, 20, true));
            var hint = Text(note, 13, false);
            hint.Margin = new Thickness(0, 1, 0, 7);
            section.Children.Add(hint);
            section.Children.Add(content);
            return Card(section, background);
        }

        private static Border Card(UIElement child, Brush background)
        {
            return new Border
            {
                Background = background,
                Padding = new Thickness(12, 8, 12, 8),
                Margin = new Thickness(0, 0, 0, 8),
                CornerRadius = new CornerRadius(6),
                Child = child
            };
        }
    }
}
