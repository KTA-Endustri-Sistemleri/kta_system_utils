import json
import socket
import time

import frappe


class _EmptyDataValue(str):
    """Empty string sentinel that safely swallows chained attribute lookups."""

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return self


_EMPTY_DATA_VALUE = _EmptyDataValue("")


class CleanDataWrapper:
    """Recursively wrap nested dicts and Frappe Documents for str.format dot access."""

    def __init__(self, obj):
        self._obj = obj

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        obj = self._obj
        if obj is None:
            return _EMPTY_DATA_VALUE
        val = None
        if isinstance(obj, dict):
            val = obj.get(name)
        else:
            try:
                val = getattr(obj, name)
            except AttributeError:
                get_fn = getattr(obj, "get", None)
                if callable(get_fn):
                    val = get_fn(name)
        if val is None:
            return _EMPTY_DATA_VALUE
        if isinstance(val, dict) or (
            callable(getattr(val, "get", None)) and callable(getattr(val, "as_dict", None))
        ):
            return CleanDataWrapper(val)
        return val

    def __str__(self):
        return "" if self._obj is None else str(self._obj)


class ZebraPrinter:
    """
    Zebra Printer Entity - Bir yazıcıyı ve onun durumunu temsil eder.
    """
    def __init__(self, printer_name, ip, port=9100):
        self.printer_name = printer_name
        self.ip = ip
        self.port = int(port)
        self.timeout = 3

    def check_connection(self):
        """Sadece TCP bağlantısının açık olup olmadığını kontrol eder."""
        try:
            with socket.create_connection((self.ip, self.port), timeout=self.timeout):
                return True
        except (socket.timeout, ConnectionRefusedError, OSError):
            return False

    def get_detailed_status(self):
        """ZPL ~HS komutu ile yazıcıdan detaylı durum bilgisi çeker. (Soket optimizasyonu)"""
        try:
            # ~HS (Host Status) komutunu gönder
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(self.timeout)
                s.connect((self.ip, self.port))
                s.sendall(b"~HS")
                
                # Yanıtı oku (3 parça bekliyoruz)
                data = s.recv(1024).decode('ascii', errors='ignore')
                
                return self._parse_hs_response(data)
        except (socket.timeout, ConnectionRefusedError, OSError):
            return {
                "status": "Offline",
                "color": "red",
                "message": "Erişilemiyor (Offline)"
            }
        except Exception as e:
            return {
                "status": "Error",
                "color": "red",
                "message": f"Sorgu Hatası: {str(e)}"
            }

    def _create_print_log(
        self, label_doctype, label_name, status, zpl, error=None, commit=True
    ):
        ZebraPrinterManager.create_print_log(
            label_doctype=label_doctype,
            label_name=label_name,
            printer=self.printer_name,
            status=status,
            zpl=zpl,
            error=error,
            user=getattr(frappe.session, "user", None) or "Administrator",
            commit=commit,
        )

    def send(self, data, label_doctype=None, label_name=None):
        """ZPL verisini yazıcıya soket üzerinden gönderir."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(self.timeout)
                s.connect((self.ip, self.port))
                s.sendall(data.encode("utf-8"))
            self._create_print_log(label_doctype, label_name, "Success", data)
            return None
        except Exception as e:
            self._create_print_log(label_doctype, label_name, "Failed", data, str(e))
            frappe.log_error(title=f"ZPL Print Error {str(e)}", message="Printer Error")
            return {"status": "error", "message": f"Failed to send label {str(e)}"}

    # Tek bir TCP bağlantısında gönderilecek maksimum ZPL sayısı.
    # Zebra yazıcılar ~32 KB buffer'a sahiptir; büyük batch'lerde overflow riskini önler.
    BATCH_CHUNK_SIZE = 10
    RECOVERABLE_PAUSED_STATUSES = frozenset(
        {"Media Out", "Ribbon Out", "Head Open", "Paused"}
    )
    STATUS_CHECK_EVERY_CHUNKS = 1
    STATUS_WAIT_TIMEOUT = 120
    STATUS_POLL_INTERVAL = 3

    def _commit_print_logs(self):
        """Commit buffered print logs once per chunk outside unit tests."""
        if not getattr(frappe.flags, "in_test", False):
            frappe.db.commit()

    @staticmethod
    def _is_ready_status(status_info):
        """Return True when Zebra ~HS status indicates the printer can accept labels."""
        if not isinstance(status_info, dict):
            return False
        return status_info.get("color") == "green" or status_info.get("status") in (
            "Ready",
            "Online",
        )

    def _wait_until_ready(self, wait_timeout, poll_interval):
        """Poll recoverable paused states (paper/ribbon/head/pause) until ready or timeout."""
        status = self.get_detailed_status() or {}
        if self._is_ready_status(status):
            return True, status, False

        if status.get("status") not in self.RECOVERABLE_PAUSED_STATUSES:
            return False, status, False

        if wait_timeout <= 0:
            return False, status, True

        deadline = time.monotonic() + float(wait_timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False, status, True
            sleep_sec = min(float(poll_interval), remaining)
            if sleep_sec > 0:
                time.sleep(sleep_sec)
            status = self.get_detailed_status() or {}
            if self._is_ready_status(status):
                return True, status, False
            if status.get("status") not in self.RECOVERABLE_PAUSED_STATUSES:
                return False, status, False

    def _log_failed_labels(self, data_list, label_doctype, label_names, error_msg):
        """Log all remaining labels in one chunked transaction as Failed."""
        errors = []
        for i, zpl in enumerate(data_list):
            lbl = label_names[i] if label_names and i < len(label_names) else None
            self._create_print_log(
                label_doctype, lbl, "Failed", zpl, error_msg, commit=False
            )
            errors.append({"label": lbl, "error": error_msg})
        self._commit_print_logs()
        return errors

    def send_batch(
        self,
        data_list,
        label_doctype=None,
        label_names=None,
        check_status=True,
        status_wait_timeout=None,
        status_poll_interval=None,
        status_check_every_chunks=None,
    ):
        """Send ZPL payloads in BATCH_CHUNK_SIZE chunks with ~HS resume wait and TCP fail-fast."""
        if not data_list:
            return []

        wait_timeout = (
            self.STATUS_WAIT_TIMEOUT
            if status_wait_timeout is None
            else status_wait_timeout
        )
        poll_interval = (
            self.STATUS_POLL_INTERVAL
            if status_poll_interval is None
            else status_poll_interval
        )
        check_every = (
            self.STATUS_CHECK_EVERY_CHUNKS
            if status_check_every_chunks is None
            else status_check_every_chunks
        )

        all_errors = []
        chunks = [
            data_list[i : i + self.BATCH_CHUNK_SIZE]
            for i in range(0, len(data_list), self.BATCH_CHUNK_SIZE)
        ]

        for chunk_idx, chunk in enumerate(chunks):
            start = chunk_idx * self.BATCH_CHUNK_SIZE
            chunk_names = (
                label_names[start : start + len(chunk)] if label_names else None
            )

            if check_status and check_every > 0 and chunk_idx % check_every == 0:
                ready, status_info, timed_out = self._wait_until_ready(
                    wait_timeout, poll_interval
                )
                if not ready:
                    base_msg = (
                        status_info.get("message")
                        or status_info.get("status")
                        or "Yazici Hazir Degil"
                    )
                    if timed_out:
                        wait_val = (
                            int(wait_timeout)
                            if wait_timeout >= 1
                            else round(wait_timeout, 2)
                        )
                        err_msg = f"{base_msg} ({wait_val} sn icinde devam edilmedi)"
                    else:
                        err_msg = base_msg
                    rem_names = label_names[start:] if label_names else None
                    all_errors.extend(
                        self._log_failed_labels(
                            data_list[start:], label_doctype, rem_names, err_msg
                        )
                    )
                    break

            chunk_errors, connection_failed = self._send_single_chunk(
                chunk, label_doctype, chunk_names
            )
            all_errors.extend(chunk_errors)
            if connection_failed:
                rem_start = start + len(chunk)
                if rem_start < len(data_list):
                    err_msg = (
                        chunk_errors[-1].get("error")
                        if chunk_errors
                        else "TCP connection failed"
                    )
                    rem_names = label_names[rem_start:] if label_names else None
                    all_errors.extend(
                        self._log_failed_labels(
                            data_list[rem_start:], label_doctype, rem_names, err_msg
                        )
                    )
                break

        return all_errors

    def _send_single_chunk(self, data_list, label_doctype, label_names):
        """Send one chunk over a single TCP socket and commit print logs once."""
        errors = []
        sent_count = 0
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(self.timeout)
                s.connect((self.ip, self.port))
                for i, zpl in enumerate(data_list):
                    lbl = label_names[i] if label_names and i < len(label_names) else None
                    try:
                        s.sendall(zpl.encode("utf-8"))
                        self._create_print_log(
                            label_doctype, lbl, "Success", zpl, commit=False
                        )
                        sent_count += 1
                    except Exception as e:
                        frappe.log_error(
                            f"Batch TCP Error (chunk item): {e}", "ZebraPrinter"
                        )
                        err_msg = str(e)
                        for rem_i in range(i, len(data_list)):
                            rem_lbl = (
                                label_names[rem_i]
                                if label_names and rem_i < len(label_names)
                                else None
                            )
                            self._create_print_log(
                                label_doctype,
                                rem_lbl,
                                "Failed",
                                data_list[rem_i],
                                err_msg,
                                commit=False,
                            )
                            errors.append({"label": rem_lbl, "error": err_msg})
                        self._commit_print_logs()
                        return errors, True
        except Exception as e:
            frappe.log_error(f"Batch TCP Error (chunk): {e}", "ZebraPrinter")
            err_msg = str(e)
            for rem_i in range(sent_count, len(data_list)):
                lbl = (
                    label_names[rem_i]
                    if label_names and rem_i < len(label_names)
                    else None
                )
                self._create_print_log(
                    label_doctype,
                    lbl,
                    "Failed",
                    data_list[rem_i],
                    err_msg,
                    commit=False,
                )
                errors.append({"label": lbl, "error": err_msg})
            self._commit_print_logs()
            return errors, True

        self._commit_print_logs()
        return errors, False


    def _parse_hs_response(self, response):
        """
        ~HS yanıtını parse eder.
        Genelde 3 satır döner, her biri <STX> ile başlar <ETX> ile biter.
        Örnek String 2: mmm,n,o,p,q,r,s,t,uuuuuuuu,v,w
        q = Media Out, r = Ribbon Out, s = Head Open, t = Pause Status
        """
        try:
            # Kontrol karakterlerini ve boşlukları temizle, satırlara böl
            lines = response.replace('\x02', '').replace('\x03', '').split('\r\n')
            lines = [l for l in lines if l.strip()]
            
            if len(lines) < 2:
                # Bazı durumlarda yanıt farklı formatta gelebilir
                return {"status": "Online", "color": "green", "message": "Çevrimiçi (Hazır)"}

            # String 1'i analiz et (Kağıt ve Duraklatma)
            s1_parts = lines[0].split(',')
            # String 2'yi analiz et (Kapak ve Ribon)
            s2_parts = lines[1].split(',')
            
            if len(s1_parts) < 3 or len(s2_parts) < 4:
                return {"status": "Online", "color": "green", "message": "Çevrimiçi"}

            media_out = s1_parts[1].strip() == "1"
            is_paused = s1_parts[2].strip() == "1"
            head_open = s2_parts[2].strip() == "1"
            ribbon_out = s2_parts[3].strip() == "1"

            if head_open:
                return {"status": "Head Open", "color": "orange", "message": "Kapak Açık"}
            if media_out:
                return {"status": "Media Out", "color": "orange", "message": "Kağıt Bitti"}
            if ribbon_out:
                return {"status": "Ribbon Out", "color": "orange", "message": "Ribon Bitti"}
            if is_paused:
                return {"status": "Paused", "color": "yellow", "message": "Duraklatıldı"}

            return {"status": "Ready", "color": "green", "message": "Yazıcı Hazır"}
            
        except Exception:
            return {"status": "Online", "color": "green", "message": "Çevrimiçi (Detay Alınamadı)"}

class MockZebraPrinter(ZebraPrinter):
    """
    Test ve geliştirme ortamı için yazıcı simülasyonu.
    Gerçek TCP bağlantısı açmaz; ZPL çıktısını log'a yazar.
    """
    def __init__(self):
        super().__init__("MOCK_PRINTER", "127.0.0.1", 9100)

    def check_connection(self):
        return True

    def get_detailed_status(self):
        return {"status": "Ready", "color": "green", "message": "Yazıcı Hazır (MOCK)"}

    def send(self, data, label_doctype=None, label_name=None):
        self._create_print_log(label_doctype, label_name, "Success", data)
        frappe.log_error(
            title="[MOCK ZEBRA] ZPL Output",
            message=data[:1000]
        )
        return None

    def send_batch(self, data_list, label_doctype=None, label_names=None):
        for i, zpl in enumerate(data_list):
            lbl = label_names[i] if label_names and i < len(label_names) else None
            self.send(zpl, label_doctype=label_doctype, label_name=lbl)
        return []

class ZebraPrinterManager:
    """
    Yazıcı listesini yöneten ve toplu işlemler yapan Entity.
    """
    def __init__(self):
        self.printers = {}

    def get_printer_instance(self, printer_name):
        """Veritabanından yazıcı bilgilerini çekip nesne oluşturur."""
        doc = frappe.get_doc("KTA Zebra Printers", printer_name, ignore_permissions=True)
        if not doc:
            return None
        
        return ZebraPrinter(
            printer_name=doc.name,
            ip=doc.ip,
            port=doc.port or 9100
        )

    def check_printer_status(self, printer_name):
        """Tek bir yazıcının detaylı durumunu döner."""
        printer = self.get_printer_instance(printer_name)
        if not printer:
            return {"status": "Error", "color": "gray", "message": "Yazıcı bulunamadı"}
        
        return printer.get_detailed_status()

    @staticmethod
    def _user_can_print(user, printer_name):
        """Kullanıcının bu yazıcıya iş gönderme izni var mı?"""
        user_roles = frappe.get_roles(user)
        allowed_roles = frappe.get_all(
            "KTA Printer Permission",
            filters={"printer": printer_name, "can_print": 1},
            pluck="role"
        )
        if not allowed_roles:
            return True  # İzin tablosu boşsa herkese açık
        return bool(set(user_roles) & set(allowed_roles))

    @staticmethod
    def get_printer_for_user(user=None):
        """Kullanıcının varsayılan veya fallback yazıcısını döndürür."""
        if frappe.conf.get("use_mock_zebra_printer") or frappe.flags.in_test:
            return MockZebraPrinter()

        if not user:
            user = frappe.session.user

        user_printer = frappe.db.get_value(
            doctype="KTA User Zebra Printers",
            filters={"user": user, "disabled": 0},
            fieldname=["printer", "fallback_printer"],
            as_dict=True
        )

        if not user_printer:
            frappe.msgprint("No default printer found for the current user.")
            return None

        # Primary printer'ı dene
        primary_printer = None
        if user_printer.printer:
            if ZebraPrinterManager._user_can_print(user, user_printer.printer):
                doc = frappe.get_doc("KTA Zebra Printers", user_printer.printer, ignore_permissions=True)
                primary_printer = ZebraPrinter(doc.name, doc.ip, doc.port or 9100)
            else:
                frappe.msgprint(f"Varsayılan yazıcıya ({user_printer.printer}) erişim izniniz yok.", alert=True)

        if primary_printer:
            # Sadece bağlantı kontrolü yapıyoruz. Eğer ayakta ise döndür
            if primary_printer.check_connection():
                return primary_printer
            
            # Bağlanamıyorsak ve fallback varsa onu dene
            if user_printer.fallback_printer:
                if ZebraPrinterManager._user_can_print(user, user_printer.fallback_printer):
                    fallback_doc = frappe.get_doc("KTA Zebra Printers", user_printer.fallback_printer, ignore_permissions=True)
                    fallback_printer = ZebraPrinter(fallback_doc.name, fallback_doc.ip, fallback_doc.port or 9100)
                    frappe.msgprint(f"Varsayılan yazıcıya ({primary_printer.printer_name}) erişilemedi, yedek yazıcı ({fallback_printer.printer_name}) kullanılıyor.", alert=True)
                    return fallback_printer
                else:
                    frappe.msgprint(f"Yedek yazıcıya ({user_printer.fallback_printer}) erişim izniniz yok.", alert=True)
            else:
                # Fallback yoksa yine de primary'i dönelim (çünkü hata logu oluşturulurken hangi yazıcıya gitmeye çalıştığı loglanmalı)
                # Ancak kullanıcıya uyarı göster
                frappe.msgprint(f"Varsayılan yazıcıya ({primary_printer.printer_name}) erişilemiyor ve yedek yazıcı tanımlanmamış.", alert=True)
                return primary_printer
        elif user_printer.fallback_printer:
            # Primary printer'a izin yoksa direkt fallback'e bakabiliriz!
            if ZebraPrinterManager._user_can_print(user, user_printer.fallback_printer):
                fallback_doc = frappe.get_doc("KTA Zebra Printers", user_printer.fallback_printer, ignore_permissions=True)
                fallback_printer = ZebraPrinter(fallback_doc.name, fallback_doc.ip, fallback_doc.port or 9100)
                frappe.msgprint(f"Varsayılan yazıcıya izniniz yok, yedek yazıcı ({fallback_printer.printer_name}) kullanılıyor.", alert=True)
                return fallback_printer

        return None

    @staticmethod
    def format_data(doctype_name, data):
        """KTA Zebra Templates üzerinden ZPL şablonuna veriyi basar. Şablon cache'lenir."""
        cache_key = f"kta_zebra_template_{doctype_name}"
        template = frappe.cache().get_value(cache_key, expires=True)

        if not template:
            doc = frappe.get_doc("KTA Zebra Templates", doctype_name, ignore_permissions=True)
            template = doc.get("zebra_template")
            if not template:
                frappe.throw(f"Zebra Template not found in KTA Zebra Templates for: {doctype_name}")
            # 1 saatlik cache
            frappe.cache().set_value(cache_key, template, expires_in_sec=3600)

        return template.format(data=CleanDataWrapper(data))

    @staticmethod
    def _get_template_meta(template_name):
        """Return cached template metadata and parsed data_sources dict."""
        meta_cache_key = f"kta_zebra_template_meta_{template_name}"
        meta = frappe.cache().get_value(meta_cache_key, expires=True)
        if not meta:
            doc = frappe.get_doc("KTA Zebra Templates", template_name, ignore_permissions=True)
            meta = {
                "editor_mode": doc.get("editor_mode") or "Raw ZPL",
                "primary_doctype": doc.get("primary_doctype") or "",
                "zebra_template": doc.get("zebra_template") or "",
                "data_sources_json": doc.get("data_sources_json") or "",
            }
            frappe.cache().set_value(meta_cache_key, meta, expires_in_sec=3600)

        raw_ds = meta.get("data_sources_json")
        if raw_ds:
            try:
                data_sources = json.loads(raw_ds) if isinstance(raw_ds, str) else raw_ds
            except (TypeError, ValueError) as exc:
                frappe.throw(
                    f"Invalid Data Sources JSON in KTA Zebra Templates '{template_name}': {exc}",
                    frappe.ValidationError,
                )
        else:
            data_sources = {}

        if isinstance(data_sources, dict) and not data_sources.get("primary_doctype") and meta.get("primary_doctype"):
            data_sources = dict(data_sources)
            data_sources["primary_doctype"] = meta["primary_doctype"]
        return meta, data_sources

    @staticmethod
    def resolve_template_data(
        template_name: str,
        docname: str | None = None,
        extra_data: dict | None = None,
        ignore_permissions: bool = False,
    ) -> dict | list[dict]:
        """Resolve declarative template data sources for a template and optional docname."""
        from kta_system_utils.kta_zebra_utils.data_resolver import resolve_context

        _, data_sources = ZebraPrinterManager._get_template_meta(template_name)
        return resolve_context(
            data_sources,
            docname=docname,
            row_index=None,
            extra_data=extra_data,
            ignore_permissions=ignore_permissions,
        )

    @staticmethod
    def render_template(
        template_name: str,
        docname: str | None = None,
        extra_data: dict | None = None,
        ignore_permissions: bool = False,
    ) -> str | list[str]:
        """Resolve template data and render ZPL in a single sanitized pass."""
        from kta_system_utils.kta_zebra_utils.data_resolver import (
            render_zpl_with_context,
            resolve_context,
        )

        meta, data_sources = ZebraPrinterManager._get_template_meta(template_name)
        zpl_template = meta.get("zebra_template")
        if not zpl_template:
            frappe.throw(f"Zebra Template not found in KTA Zebra Templates for: {template_name}")

        context = resolve_context(
            data_sources,
            docname=docname,
            row_index=None,
            extra_data=extra_data,
            ignore_permissions=ignore_permissions,
        )
        if isinstance(context, list):
            return [render_zpl_with_context(zpl_template, ctx, sanitize_dynamic=True) for ctx in context]
        return render_zpl_with_context(zpl_template, context, sanitize_dynamic=True)

    @staticmethod
    def create_print_log(
        label_doctype,
        label_name,
        printer,
        status,
        zpl,
        error=None,
        user=None,
        commit=True,
    ):
        if not label_doctype or not label_name:
            return
        try:
            frappe.get_doc({
                "doctype": "KTA Print Log",
                "label_doctype": label_doctype,
                "label_name": label_name,
                "printer": printer or None,
                "user": user or frappe.session.user or "Administrator",
                "status": status,
                "attempted_at": frappe.utils.now(),
                "error_message": error,
                "zpl_payload": zpl[:500] if zpl else None
            }).insert(ignore_permissions=True)
            if commit and not getattr(frappe.flags, "in_test", False):
                frappe.db.commit()
        except Exception as e:
            frappe.log_error(f"Print Log Creation Error: {e!s}", "KTA Print Log")

    @staticmethod
    def format_qty(qty):
        """Sayıyı tr_TR lokaline uygun (küsüratsızsa tamsayı, değilse 2 hane) formatlar."""
        from babel.numbers import format_decimal
        if qty % 1 == 0:
            return format_decimal(f"{qty:g}", locale="tr_TR")
        else:
            return format_decimal(f"{qty:.2f}", locale="tr_TR")
