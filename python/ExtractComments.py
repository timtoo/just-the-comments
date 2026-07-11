import uno
import unohelper
import os
import traceback
from com.sun.star.task import XJobExecutor


def _iter_enum(xenum):
    """Yield elements from a UNO enumeration."""
    if xenum is None:
        return
    while xenum.hasMoreElements():
        yield xenum.nextElement()


class ExtractCommentsJob(unohelper.Base, XJobExecutor):
    """UNO component that extracts comments from the active Writer document."""

    def __init__(self, ctx):
        self.ctx = ctx

    def _msgbox(self, msg, title="Extract Comments"):
        """Show a message box using the UNO toolkit."""
        try:
            smgr = self.ctx.ServiceManager
            toolkit = smgr.createInstanceWithContext("com.sun.star.awt.Toolkit", self.ctx)
            parent = toolkit.getDesktopWindow()
            # MessageBoxType.INFOBOX = 1, MessageBoxButtons.BUTTONS_OK = 0
            msgbox = toolkit.createMessageBox(parent, 1, 0, title, msg)
            msgbox.execute()
        except Exception:
            pass

    def _format_datetime(self, dt):
        """Format a LibreOffice DateTime struct as ISO-like string."""
        return f"{dt.Year:04d}-{dt.Month:02d}-{dt.Day:02d} {dt.Hours:02d}:{dt.Minutes:02d}"

    def _anchor_snippet(self, text_range, max_len=120):
        """Return a snippet of the anchor text range."""
        if text_range is None:
            return "[no anchor text]"
        try:
            txt = text_range.getString()
        except Exception:
            return "[no anchor text]"
        txt = " ".join(txt.split())
        if not txt:
            return "[no anchor text]"
        if len(txt) > max_len:
            txt = txt[:max_len].rstrip() + "…"
        return txt

    def _extract_comments(self, model):
        """Return a list of comment dictionaries from the document."""
        comments = []
        try:
            fields = model.getTextFields()
        except Exception:
            return comments
        enum = fields.createEnumeration()
        while enum.hasMoreElements():
            field = enum.nextElement()
            try:
                svc = field.getSupportedServiceNames()
            except Exception:
                continue
            if "com.sun.star.text.TextField.Annotation" not in svc:
                continue
            try:
                author = getattr(field, "Author", None) or "[unknown author]"
                content = getattr(field, "Content", None) or ""
                content = content.strip() or "[empty comment]"
                dt = getattr(field, "DateTimeValue", None)
                date_str = self._format_datetime(dt) if dt else "[unknown date]"
                anchor = self._anchor_snippet(field.getAnchor())
                comments.append({
                    "author": author,
                    "date": date_str,
                    "date_obj": dt,
                    "anchor": anchor,
                    "content": content,
                })
            except Exception:
                continue
        return comments

    def _extract_comments_from_portions(self, model):
        """Fallback: return comments found by enumerating text portions."""
        comments = []
        text = model.getText()
        for paragraph in _iter_enum(text.createEnumeration()):
            try:
                services = paragraph.getSupportedServiceNames()
            except Exception:
                continue
            if "com.sun.star.text.Paragraph" not in services:
                continue
            for portion in _iter_enum(paragraph.createEnumeration()):
                try:
                    portion_type = portion.TextPortionType
                except Exception:
                    continue
                if portion_type != "Annotation":
                    continue
                try:
                    field = portion.TextField
                    author = getattr(field, "Author", None) or "[unknown author]"
                    content = getattr(field, "Content", None) or ""
                    content = content.strip() or "[empty comment]"
                    dt = getattr(field, "DateTimeValue", None)
                    date_str = self._format_datetime(dt) if dt else "[unknown date]"
                    anchor = self._anchor_snippet(field.getAnchor())
                    comments.append({
                        "author": author,
                        "date": date_str,
                        "date_obj": dt,
                        "anchor": anchor,
                        "content": content,
                    })
                except Exception:
                    continue
        return comments

    def _source_title(self, model):
        """Return the document title, filename without extension, or Untitled."""
        try:
            props = model.getDocumentProperties()
            title = props.Title
            if title:
                return title
        except Exception:
            pass
        try:
            url = model.URL
            if url:
                # LibreOffice URLs may contain percent-encoded characters.
                # Decode manually to avoid import issues in embedded Python.
                path = url.replace("file://", "")
                # Simple percent decoding for common characters.
                import urllib.parse
                path = urllib.parse.unquote(path)
                name = os.path.basename(path)
                if name:
                    return os.path.splitext(name)[0]
        except Exception:
            pass
        return "Untitled"

    def _write_comments_document(self, model, comments):
        """Create a new Writer document containing the extracted comments."""
        controller = model.getCurrentController()
        frame = controller.getFrame()
        outdoc = frame.loadComponentFromURL("private:factory/swriter", "_blank", 0, ())

        outdoc_text = outdoc.getText()

        def insert_para(text, style=None, italic_prefix=None):
            cursor = outdoc_text.createTextCursorByRange(outdoc_text.getEnd())
            if style:
                cursor.ParaStyleName = style
            if italic_prefix and text.startswith(italic_prefix):
                cursor.CharPosture = 2  # com.sun.star.awt.FontSlant.ITALIC
                outdoc_text.insertString(cursor, italic_prefix, False)
                cursor.CharPosture = 0  # com.sun.star.awt.FontSlant.NONE
                outdoc_text.insertString(cursor, text[len(italic_prefix):], False)
            else:
                outdoc_text.insertString(cursor, text, False)
            outdoc_text.insertControlCharacter(
                cursor,
                uno.getConstantByName("com.sun.star.text.ControlCharacter.PARAGRAPH_BREAK"),
                False,
            )

        # Title.
        source_title = self._source_title(model)
        insert_para(f"Extracted Comments: {source_title}", "Title")

        for c in comments:
            insert_para(c['date'], "Heading 4")
            insert_para(f"Anchor: {c['anchor']}", italic_prefix="Anchor: ")
            insert_para(f"Author: {c['author']}", italic_prefix="Author: ")
            insert_para(f"Comment: {c['content']}", italic_prefix="Comment: ")
            insert_para("")

    def trigger(self, args):
        """Entry point invoked by the menu item."""
        try:
            smgr = self.ctx.ServiceManager
            desktop = smgr.createInstanceWithContext("com.sun.star.frame.Desktop", self.ctx)
            model = desktop.getCurrentComponent()

            if model is None:
                self._msgbox("Please open a Writer document first.")
                return

            if not model.supportsService("com.sun.star.text.TextDocument"):
                self._msgbox("The active document is not a Writer text document.")
                return

            comments = self._extract_comments(model)
            if not comments:
                comments = self._extract_comments_from_portions(model)
            if not comments:
                self._msgbox("No comments found.")
                return

            if args == "dateOrder":
                # Sort by datetime; missing dates go to the end.
                def _sort_key(c):
                    dt = c.get("date_obj")
                    if dt is None:
                        return (1, "")
                    return (0, (dt.Year, dt.Month, dt.Day, dt.Hours, dt.Minutes, dt.Seconds, dt.NanoSeconds))
                comments.sort(key=_sort_key)

            self._write_comments_document(model, comments)

        except Exception as e:
            self._msgbox(f"An error occurred while extracting comments:\n{e}\n\n{traceback.format_exc()}")


# Register the UNO component.
g_ImplementationHelper = unohelper.ImplementationHelper()
g_ImplementationHelper.addImplementation(
    ExtractCommentsJob,
    "ca.vaults.justthecomments.do",
    ("com.sun.star.task.Job",),
)
