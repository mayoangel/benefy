"""Pruebas mínimas y sin red para los contratos de Benef AI."""

import os
import unittest
from unittest.mock import patch

import requests
from fastapi import HTTPException

import knowledge
import queries


class BackendRequestTests(unittest.TestCase):
    @patch.dict(os.environ, {"BACKEND_API_URL": ""})
    def test_sin_backend_url_es_503(self):
        with self.assertRaises(HTTPException) as ctx:
            queries._backend_request("/mi/contexto/", "token")
        self.assertEqual(ctx.exception.status_code, 503)

    @patch.dict(os.environ, {"BACKEND_API_URL": "http://backend:8000/api/v1"})
    @patch("queries.requests.get", side_effect=requests.exceptions.Timeout)
    def test_timeout_es_504(self, _):
        with self.assertRaises(HTTPException) as ctx:
            queries._backend_request("/mi/contexto/", "token")
        self.assertEqual(ctx.exception.status_code, 504)

    @patch.dict(os.environ, {"BACKEND_API_URL": "http://backend:8000/api/v1"})
    @patch("queries.requests.get")
    def test_error_de_red_es_503(self, get):
        get.side_effect = requests.exceptions.ConnectionError()
        with self.assertRaises(HTTPException) as ctx:
            queries._backend_request("/mi/contexto/", "token")
        self.assertEqual(ctx.exception.status_code, 503)

    @patch.dict(os.environ, {"BACKEND_API_URL": "http://backend:8000/api/v1"})
    @patch("queries.requests.get")
    def test_respuesta_invalida_es_502(self, get):
        get.return_value.status_code = 200
        get.return_value.json.side_effect = ValueError()
        with self.assertRaises(HTTPException) as ctx:
            queries._backend_request("/mi/contexto/", "token")
        self.assertEqual(ctx.exception.status_code, 502)

    @patch.dict(os.environ, {"BACKEND_API_URL": "http://backend:8000/api/v1"})
    @patch("queries.requests.get")
    def test_conserva_estado_y_payload_del_backend(self, get):
        get.return_value.status_code = 403
        get.return_value.json.return_value = {"detail": "sin acceso"}
        status, payload = queries._backend_request("/mi/contexto/", "token")
        self.assertEqual(status, 403)
        self.assertEqual(payload, {"detail": "sin acceso"})


class AccessValidationTests(unittest.TestCase):
    def test_permite_negocio_del_contexto(self):
        with patch.object(queries, "_backend_request", return_value=(200, {
            "negocios": [{"id": 1}], "es_admin_sistema": False,
        })):
            self.assertIsNone(queries.validar_acceso_negocio("token", 1))

    def test_rechaza_negocio_ajeno(self):
        with patch.object(queries, "_backend_request", return_value=(200, {
            "negocios": [{"id": 1}], "es_admin_sistema": False,
        })):
            with self.assertRaises(HTTPException) as ctx:
                queries.validar_acceso_negocio("token", 2)
        self.assertEqual(ctx.exception.status_code, 403)

    def test_rechaza_admin_sistema(self):
        with patch.object(queries, "_backend_request", return_value=(200, {
            "negocios": [{"id": 1}], "es_admin_sistema": True,
        })):
            with self.assertRaises(HTTPException) as ctx:
                queries.validar_acceso_negocio("token", 1)
        self.assertEqual(ctx.exception.status_code, 403)

    def test_contexto_invalido_es_502(self):
        with patch.object(queries, "_backend_request", return_value=(200, [])):
            with self.assertRaises(HTTPException) as ctx:
                queries.validar_acceso_negocio("token", 1)
        self.assertEqual(ctx.exception.status_code, 502)


class ContextoChatTests(unittest.TestCase):
    def test_contexto_incluye_sucursal_y_conserva_error(self):
        capturado = {}

        def request(path, token, params=None):
            capturado.update(path=path, token=token, params=params)
            return 200, {"usuario": {"nombre_completo": "Ana"}}

        with patch.object(queries, "_backend_request", side_effect=request):
            datos = queries.consultar_contexto("token", 7, sucursal_id=11)
        self.assertEqual(datos["usuario"]["nombre_completo"], "Ana")
        self.assertEqual(capturado["path"], "/negocios/7/benef-ai/contexto/")
        self.assertEqual(capturado["params"], {"sucursal": 11})

    def test_contexto_invalido_es_502(self):
        with patch.object(queries, "_backend_request", return_value=(200, [])):
            with self.assertRaises(HTTPException) as ctx:
                queries.consultar_contexto("token", 7)
        self.assertEqual(ctx.exception.status_code, 502)


class AnaliticaChatTests(unittest.TestCase):
    def test_analitica_envia_parametros_acotados(self):
        capturado = {}
        consulta = queries.AnaliticaConsulta(
            negocio_id=7,
            tema="clientes",
            periodo="ultimos_30_dias",
            orden="visitas",
            limite=5,
            incluir_inactivos=True,
        )

        def backend_get(path, token, params=None, *, negocio_id, timeout=None):
            capturado.update(path=path, params=params, negocio_id=negocio_id)
            return {"resultados": []}

        with patch.object(queries, "_backend_get", side_effect=backend_get):
            datos = queries.consultar_analitica(consulta, "token")
        self.assertEqual(datos, {"resultados": []})
        self.assertEqual(capturado["path"], "/negocios/7/benef-ai/analitica/")
        self.assertEqual(capturado["params"]["tema"], "clientes")
        self.assertEqual(capturado["params"]["limite"], 5)
        self.assertEqual(capturado["params"]["incluir_inactivos"], "true")

    def test_conocimiento_devuelve_tema_y_temas_disponibles(self):
        datos = queries.consultar_conocimiento("cupones")
        self.assertEqual(datos["tema"], "cupones")
        self.assertIn("contenido", datos)
        self.assertIn("cupones", queries.temas_conocimiento())


class ConocimientoReglasTests(unittest.TestCase):
    def contenido(self, tema):
        return " ".join(knowledge.obtener_tema(tema).contenido.split()).lower()

    def test_version_actualizada(self):
        self.assertEqual(knowledge.VERSION, "2026-11-28")

    def test_no_reaparecen_afirmaciones_prohibidas(self):
        prohibidas = (
            "se valida una sola vez",
            "se consume al confirmar, no al terminar el contador",
            "el empleado registra visitas y valida canjes",
            "solo operan en las sucursales",
            "la operación de su sucursal",
        )
        for tema in knowledge.TEMAS.values():
            texto = " ".join(tema.contenido.split()).lower()
            for frase in prohibidas:
                self.assertNotIn(
                    frase, texto,
                    f"La afirmación prohibida reaparece en {tema.id}.",
                )

    def test_general_no_sugiere_validacion_de_canjes_por_personal(self):
        general = self.contenido("general")
        self.assertIn("canjearlos desde la experiencia del cliente", general)
        self.assertNotIn("validar canjes", general)

    def test_visitas_aclara_quien_registra_y_notificacion_interna(self):
        visitas = self.contenido("visitas")
        self.assertIn("el personal no registra visitas ni las valida", visitas)
        self.assertIn("no genera otra notificación interna", visitas)
        self.assertIn("notificación interna en la bandeja del cliente", visitas)
        self.assertIn("no se envía push", visitas)

    def test_canje_lo_inicia_el_cliente_y_el_personal_solo_consulta(self):
        canjes = self.contenido("canjes")
        self.assertIn("lo inicia el cliente", canjes)
        self.assertIn("se consume en esa misma operación", canjes)
        self.assertIn("no hay una confirmación posterior", canjes)
        self.assertIn("solo consultan los canjes", canjes)
        self.assertIn("sin sucursal no se atribuyen a ninguna sucursal", canjes)

    def test_cupones_canje_unico_vencimiento_efectivo_y_notificacion(self):
        cupones = self.contenido("cupones")
        self.assertIn("lo canjea una sola vez", cupones)
        self.assertIn("llega o pasa queda vencido", cupones)
        self.assertIn("notificación interna en la bandeja del cliente", cupones)
        self.assertIn("los reintentos idempotentes no duplican", cupones)
        self.assertIn("no se envían notificaciones push", cupones)

    def test_equipo_no_atribuye_registro_de_visitas_ni_canje_al_personal(self):
        equipo = self.contenido("equipo")
        self.assertIn("el personal no registra visitas ni valida canjes", equipo)
        self.assertIn("consulta la actividad", equipo)
        self.assertNotIn("el empleado registra visitas", equipo)


if __name__ == "__main__":
    unittest.main()
