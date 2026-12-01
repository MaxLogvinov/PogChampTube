// External file instead of an inline script: keeps CSP `script-src 'self'`.
window.addEventListener("load", function () {
  window.ui = SwaggerUIBundle({
    url: "/openapi.json",
    dom_id: "#swagger-ui",
    deepLinking: true,
    // "Try it out" must pass the CSRF check like the SPA does (ADR-0006).
    requestInterceptor: function (req) {
      req.headers["X-Requested-With"] = "XMLHttpRequest";
      return req;
    },
  });
});
