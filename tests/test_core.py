import unittest
from threading import Thread

from framefloat_core import FramePacket, LatestFrameMailbox, RateMeter, cover_source_rect


def packet(sequence):
    return FramePacket(sequence, float(sequence), None)


class MailboxTests(unittest.TestCase):
    def test_latest_frame_only(self):
        mailbox = LatestFrameMailbox()
        self.assertTrue(mailbox.publish(packet(1)))
        self.assertFalse(mailbox.publish(packet(2)))
        self.assertFalse(mailbox.publish(packet(3)))
        self.assertEqual(mailbox.take().sequence, 3)
        self.assertIsNone(mailbox.take())
        self.assertTrue(mailbox.publish(packet(4)))
        self.assertEqual(mailbox.take().sequence, 4)

    def test_slow_consumer_has_one_wakeup_and_one_frame(self):
        mailbox = LatestFrameMailbox()
        wakeups = []

        def producer():
            for i in range(1, 10001):
                if mailbox.publish(packet(i)):
                    wakeups.append(i)

        thread = Thread(target=producer)
        thread.start()
        thread.join()
        self.assertEqual(wakeups, [1])
        self.assertEqual(mailbox.take().sequence, 10000)
        self.assertTrue(mailbox.publish(packet(10001)))


class GeometryTests(unittest.TestCase):
    def test_same_aspect(self):
        self.assertEqual(cover_source_rect(1280, 720, 640, 360), (0, 0, 1280, 720))

    def test_square_window(self):
        self.assertEqual(cover_source_rect(1280, 720, 300, 300), (280, 0, 720, 720))

    def test_wide_window(self):
        self.assertEqual(cover_source_rect(1280, 720, 800, 200), (0, 200, 1280, 320))

    def test_invalid_dimensions(self):
        with self.assertRaises(ValueError):
            cover_source_rect(1280, 720, 0, 200)


class RateTests(unittest.TestCase):
    def test_measurement_and_stall(self):
        meter = RateMeter(window=2.0)
        for i in range(31):
            meter.tick(i / 30)
        self.assertAlmostEqual(meter.rate(1.0), 30.0)
        self.assertLess(meter.rate(1.5), 30.0)
        self.assertEqual(meter.rate(3.1), 0.0)

    def test_one_event_is_not_a_rate(self):
        self.assertEqual(RateMeter().tick(0), 0.0)


if __name__ == '__main__':
    unittest.main()
