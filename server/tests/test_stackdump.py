"""stackdump: every thread's stack in ONE log record (several workers dumping at once interleaved unreadably)."""
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import stackdump  # noqa: E402


class StackDumpTest(unittest.TestCase):
    def test_one_record_with_every_thread(self):
        ev = threading.Event()

        def parked_somewhere():
            ev.wait(5)
        t = threading.Thread(target=parked_somewhere, name="parked")
        t.start()
        try:
            with self.assertLogs("earthd.stackdump", "WARNING") as cm:
                stackdump.dump("cell (14, 1, 2)'s plans still being made")
        finally:
            ev.set()
            t.join(5)
        self.assertEqual(len(cm.records), 1)
        text = cm.output[0]
        self.assertIn("cell (14, 1, 2)", text)
        self.assertIn("parked_somewhere", text)
        self.assertIn("test_one_record_with_every_thread", text)

    def test_watch_cancelled_in_time_says_nothing(self):
        w = stackdump.watch(0.3, "never")
        w.cancel()
        time.sleep(0.4)
        with self.assertRaises(AssertionError):
            with self.assertLogs("earthd.stackdump", "WARNING"):
                pass


    def test_the_working_thread_is_not_lost_behind_idle_pool_threads(self):
        """faulthandler stops at 100 threads, the newest first: the one at work, begun first, was missing (#174)."""
        from concurrent.futures import ThreadPoolExecutor
        ev, on = threading.Event(), threading.Barrier(111)

        def the_one_at_work():
            ev.wait(20)
        t = threading.Thread(target=the_one_at_work, name="at-work")
        t.start()
        ex = ThreadPoolExecutor(110)
        try:
            for _ in range(110):
                ex.submit(on.wait, 20)
            on.wait(20)
            time.sleep(0.2)
            with self.assertLogs("earthd.stackdump", "WARNING") as cm:
                stackdump.dump("a slow tile")
        finally:
            ev.set()
            t.join(5)
            ex.shutdown()
        self.assertIn("the_one_at_work", cm.output[0])
        self.assertIn("[at-work]", cm.output[0])
        self.assertIn("more idle pool threads)", cm.output[0])

    def test_a_threads_stack(self):
        self.assertIn("test_a_threads_stack", stackdump.thread_stack(threading.get_ident()))
        self.assertEqual(stackdump.thread_stack(-1), "")


if __name__ == "__main__":
    unittest.main()
