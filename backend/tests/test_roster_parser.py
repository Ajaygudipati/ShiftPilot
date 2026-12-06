import unittest
from io import BytesIO

from openpyxl import Workbook
from app.roster import preview_workbook


class MemoryUpload:
    filename = "roster.xlsx"

    def __init__(self, content):
        self.content = content

    async def read(self):
        return self.content


class RosterMatrixParserTests(unittest.TestCase):
    def test_detects_date_day_matrix_and_preserves_off_status(self):
        wb=Workbook(); ws=wb.active; ws.title="Roster"
        ws.append(["Leave"]+[None]*8)
        ws.append(["A"]+[8]*8)
        ws.append(["B"]+[8]*8)
        ws.append(["C"]+[8]*8)
        ws.append(["Date","23-Nov","24-Nov","25-Nov","26-Nov","27-Nov","28-Nov","29-Nov","30-Nov"])
        ws.append(["Day","Mon","Tue","Wed","Thu","Fri","Sat","Sun","Mon"])
        ws.append(["v-analyst1","A","A","OFF","A","L","A","A","A"])
        ws.append(["v-analyst2","C","C","C","OFF","C","C","C","C"])
        stream=BytesIO(); wb.save(stream); stream.seek(0)
        # Starlette's in-memory UploadFile.read() completes without yielding. Drive
        # this coroutine directly so the test does not depend on Windows loop sockets.
        operation=preview_workbook(MemoryUpload(stream.getvalue()))
        try:
            operation.send(None)
        except StopIteration as result:
            parsed=result.value
        else:
            self.fail("In-memory workbook preview unexpectedly yielded control")
        self.assertEqual(parsed["mapping"]["status"],"detected")
        self.assertEqual([a["alias"] for a in parsed["analysts"]],["v-analyst1","v-analyst2"])
        self.assertEqual(len(parsed["analysts"][0]["entries"]),8)
        self.assertEqual(parsed["analysts"][0]["entries"][2]["code"],"OFF")


if __name__=="__main__": unittest.main()
