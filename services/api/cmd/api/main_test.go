package main

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestO1_Healthz(t *testing.T) {
	rec := httptest.NewRecorder()
	newRouter(routerDeps{}).ServeHTTP(rec, httptest.NewRequestWithContext(t.Context(), http.MethodGet, "/healthz", nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d, want 200", rec.Code)
	}
}

type handlerRoundTripper struct {
	handler http.Handler
}

func (rt handlerRoundTripper) RoundTrip(req *http.Request) (*http.Response, error) {
	rec := httptest.NewRecorder()
	rt.handler.ServeHTTP(rec, req)
	return rec.Result(), nil
}

func TestNFR8_HealthcheckProbe(t *testing.T) {
	client := &http.Client{Transport: handlerRoundTripper{handler: newRouter(routerDeps{})}}

	if err := runHealthcheck(t.Context(), client, "http://127.0.0.1:8080/healthz"); err != nil {
		t.Fatalf("expected healthy probe, got error: %v", err)
	}
	if err := runHealthcheck(t.Context(), client, "http://127.0.0.1:8080/does-not-exist"); err == nil {
		t.Fatalf("expected error on 404 probe, got nil")
	}
}
