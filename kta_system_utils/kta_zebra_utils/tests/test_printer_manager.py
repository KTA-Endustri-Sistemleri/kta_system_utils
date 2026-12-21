# Copyright (c) 2026, KTA Endustri Sistemleri San. ve Tic. Ltd. Sti. and Contributors
# See license.txt

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from kta_system_utils.kta_zebra_utils.printer_manager import ZebraPrinter


class TestZebraPrinterBatchResilience(unittest.TestCase):
	def _make_printer(self):
		return ZebraPrinter("TEST-ZEBRA", "192.0.2.10", 9100)

	@staticmethod
	def _hs_payload(media_out=0, is_paused=0, head_open=0, ribbon_out=0, buffer_full=0):
		s1 = f"000,{media_out},{is_paused},0000,000,{buffer_full},0,0,000,0,0,0"
		s2 = f"000,0,{head_open},{ribbon_out},0,0,0,0,00000000,0,0"
		return f"\x02{s1}\x03\r\n\x02{s2}\x03\r\n"

	def test_send_batch_chunks_by_10_and_commits_once_per_chunk(self):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(25)]
		names = [f"LBL-{i:03d}" for i in range(25)]
		mock_socket = MagicMock()

		with (
			patch.object(
				printer,
				"get_detailed_status",
				return_value={"status": "Ready", "color": "green", "message": "Ready"},
			),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep") as mock_sleep,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
				return_value=mock_socket,
			) as socket_cls,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"
			) as mock_log,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.frappe.flags",
				SimpleNamespace(in_test=False),
			),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit") as mock_commit,
		):
			errors = printer.send_batch(zpls, label_doctype="KTA Stock Label", label_names=names)

		self.assertEqual(errors, [])
		self.assertEqual(socket_cls.call_count, 3)
		self.assertEqual(mock_sleep.call_count, 2)
		self.assertEqual(mock_log.call_count, 25)
		self.assertTrue(all(call.kwargs.get("commit") is False for call in mock_log.call_args_list))
		self.assertEqual(mock_commit.call_count, 3)

	def test_send_batch_tcp_connect_fail_fast_aborts_and_reports_every_label(self):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(30)]
		names = [f"LBL-{i:03d}" for i in range(30)]

		failing_socket = MagicMock()
		failing_socket.__enter__.return_value.connect.side_effect = OSError("timed out")

		with (
			patch.object(
				printer,
				"get_detailed_status",
				return_value={"status": "Ready", "color": "green", "message": "Ready"},
			),
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
				return_value=failing_socket,
			) as socket_cls,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"
			) as mock_log,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.frappe.flags",
				SimpleNamespace(in_test=False),
			),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit") as mock_commit,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.log_error"),
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				tcp_connect_retries=0,
			)

		self.assertEqual(socket_cls.call_count, 1)
		self.assertEqual(len(errors), 30)
		self.assertEqual([e["label"] for e in errors], names)
		self.assertTrue(all("timed out" in e["error"] for e in errors))
		self.assertEqual(mock_log.call_count, 30)
		self.assertEqual(mock_commit.call_count, 2)

	def test_send_batch_waits_for_paper_change_and_auto_resumes(self):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(25)]
		names = [f"LBL-{i:03d}" for i in range(25)]
		mock_socket = MagicMock()

		statuses = [
			{"status": "Ready", "color": "green", "message": "Ready"},
			{"status": "Media Out", "color": "orange", "message": "Paper Out"},
			{"status": "Head Open", "color": "orange", "message": "Head Open"},
			{"status": "Paused", "color": "yellow", "message": "Paused"},
			{"status": "Ready", "color": "green", "message": "Ready"},
			{"status": "Ready", "color": "green", "message": "Ready"},
		]

		with (
			patch.object(printer, "get_detailed_status", side_effect=statuses),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep") as mock_sleep,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
				return_value=mock_socket,
			) as socket_cls,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"
			) as mock_log,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit"),
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				status_wait_timeout=10,
				status_poll_interval=0.01,
				inter_chunk_delay=0,
			)

		self.assertEqual(errors, [])
		self.assertEqual(socket_cls.call_count, 3)
		self.assertEqual(mock_log.call_count, 25)
		self.assertTrue(all(call.kwargs.get("status") == "Success" for call in mock_log.call_args_list))
		self.assertEqual(mock_sleep.call_count, 3)

	def test_send_batch_times_out_recoverable_pause_and_marks_remaining_failed(self):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(25)]
		names = [f"LBL-{i:03d}" for i in range(25)]
		mock_socket = MagicMock()

		statuses = [
			{"status": "Ready", "color": "green", "message": "Ready"},
			{"status": "Media Out", "color": "orange", "message": "Paper Out"},
			{"status": "Media Out", "color": "orange", "message": "Paper Out"},
			{"status": "Media Out", "color": "orange", "message": "Paper Out"},
		]
		monotonic_ticks = iter([0.0, 0.0, 0.5, 1.1])

		with (
			patch.object(printer, "get_detailed_status", side_effect=statuses),
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.time.monotonic",
				side_effect=lambda: next(monotonic_ticks),
			),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep"),
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
				return_value=mock_socket,
			) as socket_cls,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"
			) as mock_log,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit"),
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				status_wait_timeout=1,
				status_poll_interval=0.5,
			)

		self.assertEqual(socket_cls.call_count, 1)
		self.assertEqual(len(errors), 15)
		self.assertEqual([e["label"] for e in errors], names[10:])
		self.assertTrue(all("1 sn" in e["error"] for e in errors))
		statuses_logged = [call.kwargs.get("status") for call in mock_log.call_args_list]
		self.assertEqual(statuses_logged.count("Success"), 10)
		self.assertEqual(statuses_logged.count("Failed"), 15)

	def test_send_batch_aborts_immediately_if_printer_goes_offline_during_wait(self):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(15)]
		names = [f"LBL-{i:03d}" for i in range(15)]

		statuses = [
			{"status": "Media Out", "color": "orange", "message": "Paper Out"},
			{"status": "Offline", "color": "red", "message": "Offline"},
		]

		with (
			patch.object(printer, "get_detailed_status", side_effect=statuses),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep") as mock_sleep,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.socket.socket") as socket_cls,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit"),
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				status_wait_timeout=120,
				status_poll_interval=0.01,
			)

		socket_cls.assert_not_called()
		self.assertEqual(mock_sleep.call_count, 1)
		self.assertEqual(len(errors), 15)
		self.assertEqual(errors[0]["error"], "Offline")

	def test_non_standard_hs_response_treated_as_online_and_check_status_false_bypasses(
		self,
	):
		printer = self._make_printer()
		parsed_short = printer._parse_hs_response("UNEXPECTED")
		self.assertEqual(parsed_short["status"], "Online")
		self.assertEqual(parsed_short["color"], "green")

		parsed_ready = printer._parse_hs_response(self._hs_payload())
		self.assertEqual(parsed_ready["status"], "Ready")
		self.assertEqual(parsed_ready["color"], "green")

		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(12)]
		names = [f"LBL-{i:03d}" for i in range(12)]
		mock_socket = MagicMock()

		with (
			patch.object(printer, "get_detailed_status") as mock_status,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
				return_value=mock_socket,
			),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep"),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"),
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.frappe.flags",
				SimpleNamespace(in_test=False),
			),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit") as mock_commit,
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				check_status=False,
			)

		self.assertEqual(errors, [])
		mock_status.assert_not_called()
		self.assertEqual(mock_commit.call_count, 2)

	def test_get_detailed_status_returns_busy_on_recv_timeout_and_offline_on_connect_timeout(
		self,
	):
		printer = self._make_printer()

		busy_socket = MagicMock()
		busy_socket.__enter__.return_value.recv.side_effect = TimeoutError("timed out")
		with patch(
			"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
			return_value=busy_socket,
		):
			busy_status = printer.get_detailed_status()
		self.assertEqual(busy_status["status"], "Busy")
		self.assertEqual(busy_status["color"], "yellow")

		offline_socket = MagicMock()
		offline_socket.__enter__.return_value.connect.side_effect = TimeoutError("timed out")
		with patch(
			"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
			return_value=offline_socket,
		):
			offline_status = printer.get_detailed_status()
		self.assertEqual(offline_status["status"], "Offline")
		self.assertEqual(offline_status["color"], "red")

	def test_parse_hs_response_detects_buffer_full(self):
		printer = self._make_printer()
		parsed = printer._parse_hs_response(self._hs_payload(buffer_full=1))
		self.assertEqual(parsed["status"], "Buffer Full")
		self.assertEqual(parsed["color"], "yellow")

	def test_send_batch_retries_transient_offline_after_first_chunk_and_completes(self):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(25)]
		names = [f"LBL-{i:03d}" for i in range(25)]
		mock_socket = MagicMock()

		statuses = [
			{"status": "Ready", "color": "green", "message": "Ready"},
			{"status": "Offline", "color": "red", "message": "Erişilemiyor (Offline)"},
			{"status": "Offline", "color": "red", "message": "Erişilemiyor (Offline)"},
			{"status": "Ready", "color": "green", "message": "Ready"},
			{"status": "Ready", "color": "green", "message": "Ready"},
		]

		with (
			patch.object(printer, "get_detailed_status", side_effect=statuses),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep") as mock_sleep,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
				return_value=mock_socket,
			) as socket_cls,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"
			) as mock_log,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit"),
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				inter_chunk_delay=0,
				transient_offline_retries=4,
				transient_offline_delay=0.01,
			)

		self.assertEqual(errors, [])
		self.assertEqual(socket_cls.call_count, 3)
		self.assertEqual(mock_sleep.call_count, 2)
		self.assertEqual(mock_log.call_count, 25)
		self.assertTrue(all(call.kwargs.get("status") == "Success" for call in mock_log.call_args_list))

	def test_send_batch_aborts_after_transient_offline_retries_exhausted_on_second_chunk(
		self,
	):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(25)]
		names = [f"LBL-{i:03d}" for i in range(25)]
		mock_socket = MagicMock()

		statuses = [
			{"status": "Ready", "color": "green", "message": "Ready"},
			{"status": "Offline", "color": "red", "message": "Erişilemiyor (Offline)"},
			{"status": "Offline", "color": "red", "message": "Erişilemiyor (Offline)"},
			{"status": "Offline", "color": "red", "message": "Erişilemiyor (Offline)"},
		]

		with (
			patch.object(printer, "get_detailed_status", side_effect=statuses),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep") as mock_sleep,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
				return_value=mock_socket,
			) as socket_cls,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"
			) as mock_log,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit"),
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				inter_chunk_delay=0,
				transient_offline_retries=2,
				transient_offline_delay=0.01,
			)

		self.assertEqual(socket_cls.call_count, 1)
		self.assertEqual(mock_sleep.call_count, 2)
		self.assertEqual(len(errors), 15)
		self.assertEqual([e["label"] for e in errors], names[10:])
		self.assertTrue(all(e["error"] == "Erişilemiyor (Offline)" for e in errors))
		statuses_logged = [call.kwargs.get("status") for call in mock_log.call_args_list]
		self.assertEqual(statuses_logged.count("Success"), 10)
		self.assertEqual(statuses_logged.count("Failed"), 15)

	def test_send_batch_fails_fast_on_offline_before_first_chunk(self):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(15)]
		names = [f"LBL-{i:03d}" for i in range(15)]

		with (
			patch.object(
				printer,
				"get_detailed_status",
				return_value={
					"status": "Offline",
					"color": "red",
					"message": "Erişilemiyor (Offline)",
				},
			),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep") as mock_sleep,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.socket.socket") as socket_cls,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"
			) as mock_log,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit"),
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				transient_offline_retries=4,
			)

		socket_cls.assert_not_called()
		mock_sleep.assert_not_called()
		self.assertEqual(len(errors), 15)
		self.assertEqual(mock_log.call_count, 15)
		self.assertTrue(all(call.kwargs.get("status") == "Failed" for call in mock_log.call_args_list))

	def test_send_batch_busy_falls_through_after_retries_when_tcp_reachable(self):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(15)]
		names = [f"LBL-{i:03d}" for i in range(15)]
		mock_socket = MagicMock()

		statuses = [
			{"status": "Ready", "color": "green", "message": "Ready"},
			{"status": "Busy", "color": "yellow", "message": "Busy"},
			{"status": "Busy", "color": "yellow", "message": "Busy"},
			{"status": "Busy", "color": "yellow", "message": "Busy"},
		]

		with (
			patch.object(printer, "get_detailed_status", side_effect=statuses),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep") as mock_sleep,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
				return_value=mock_socket,
			) as socket_cls,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"
			) as mock_log,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit"),
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				inter_chunk_delay=0,
				status_wait_timeout=30,
				status_poll_interval=0.01,
				busy_fallback_retries=2,
			)

		self.assertEqual(errors, [])
		self.assertEqual(socket_cls.call_count, 2)
		self.assertEqual(mock_sleep.call_count, 2)
		self.assertEqual(mock_log.call_count, 15)
		self.assertTrue(all(call.kwargs.get("status") == "Success" for call in mock_log.call_args_list))

	def test_send_batch_waits_and_resumes_on_buffer_full(self):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(15)]
		names = [f"LBL-{i:03d}" for i in range(15)]
		mock_socket = MagicMock()

		statuses = [
			{"status": "Ready", "color": "green", "message": "Ready"},
			{"status": "Buffer Full", "color": "yellow", "message": "Buffer Full"},
			{"status": "Ready", "color": "green", "message": "Ready"},
		]

		with (
			patch.object(printer, "get_detailed_status", side_effect=statuses),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep") as mock_sleep,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
				return_value=mock_socket,
			) as socket_cls,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"
			) as mock_log,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit"),
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				inter_chunk_delay=0,
				status_wait_timeout=10,
				status_poll_interval=0.01,
			)

		self.assertEqual(errors, [])
		self.assertEqual(socket_cls.call_count, 2)
		self.assertEqual(mock_sleep.call_count, 1)
		self.assertEqual(mock_log.call_count, 15)

	def test_send_batch_retries_transient_tcp_connect_before_aborting(self):
		printer = self._make_printer()
		zpls = [f"^XA^FD{i}^FS^XZ" for i in range(15)]
		names = [f"LBL-{i:03d}" for i in range(15)]

		ok_socket_1 = MagicMock()
		flaky_socket_1 = MagicMock()
		flaky_socket_1.__enter__.return_value.connect.side_effect = TimeoutError("timed out")
		flaky_socket_2 = MagicMock()
		flaky_socket_2.__enter__.return_value.connect.side_effect = ConnectionRefusedError("refused")
		ok_socket_2 = MagicMock()

		with (
			patch.object(
				printer,
				"get_detailed_status",
				return_value={"status": "Ready", "color": "green", "message": "Ready"},
			),
			patch("kta_system_utils.kta_zebra_utils.printer_manager.time.sleep") as mock_sleep,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.socket.socket",
				side_effect=[ok_socket_1, flaky_socket_1, flaky_socket_2, ok_socket_2],
			) as socket_cls,
			patch(
				"kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.create_print_log"
			) as mock_log,
			patch("kta_system_utils.kta_zebra_utils.printer_manager.frappe.db.commit"),
		):
			errors = printer.send_batch(
				zpls,
				label_doctype="KTA Stock Label",
				label_names=names,
				inter_chunk_delay=0,
				tcp_connect_retries=2,
				tcp_connect_retry_delay=0.01,
			)

		self.assertEqual(errors, [])
		self.assertEqual(socket_cls.call_count, 4)
		self.assertEqual(mock_sleep.call_count, 2)
		self.assertEqual(mock_log.call_count, 15)
		self.assertTrue(all(call.kwargs.get("status") == "Success" for call in mock_log.call_args_list))
		self.assertEqual(ok_socket_1.__enter__.return_value.sendall.call_count, 10)
		self.assertEqual(ok_socket_2.__enter__.return_value.sendall.call_count, 5)
