package webui

import (
	"os"
	"path/filepath"
	"testing"
)

func TestConfigGuards(t *testing.T) {
	root := t.TempDir()
	jwt := filepath.Join(root, "jwt")
	pw := filepath.Join(root, "password")
	if e := os.WriteFile(jwt, []byte("separate-upstream-key-for-test-only-12345\n"), 0600); e != nil {
		t.Fatal(e)
	}
	if e := os.WriteFile(pw, []byte("separate-browser-password"), 0600); e != nil {
		t.Fatal(e)
	}
	env := map[string]string{"VATIOLENS_WEB_LISTEN": "127.0.0.1:8080", "VATIOLENS_WEB_TLS_CERT": "", "VATIOLENS_WEB_TLS_KEY": "", "VATIOLENS_WEB_ALLOW_HTTP": "true", "VATIOLENS_WEB_API_URL": "http://127.0.0.1:3000", "VATIOLENS_WEB_ALLOW_API_HTTP": "true", "VATIOLENS_WEB_JWT_FILE": jwt, "VATIOLENS_WEB_PASSWORD_FILE": pw, "VATIOLENS_WEB_USER": "viewer", "VATIOLENS_WEB_GRID_SOURCE": "grid-test", "VATIOLENS_WEB_INVERTER_SOURCE": "inv-test", "VATIOLENS_WEB_CANDIDATE_DIRECTIONS": "false", "VATIOLENS_WEB_GRID_MAX_AGE": "30s", "VATIOLENS_WEB_INVERTER_MAX_AGE": "120s", "VATIOLENS_WEB_MAX_PAIR_SKEW": "45s", "VATIOLENS_WEB_DEADBAND_W": "50", "VATIOLENS_WEB_API_CA": ""}
	for k, v := range env {
		t.Setenv(k, v)
	}
	c, e := LoadConfig()
	if e != nil || c.Policy.CandidateDirections {
		t.Fatal("valid baseline", e)
	}
	for _, x := range []struct{ k, v string }{{"VATIOLENS_WEB_ALLOW_HTTP", "false"}, {"VATIOLENS_WEB_ALLOW_API_HTTP", "false"}, {"VATIOLENS_WEB_API_URL", "http://example.test/a"}, {"VATIOLENS_WEB_API_URL", "http://user:pass@example.test"}, {"VATIOLENS_WEB_INVERTER_SOURCE", "grid-test"}, {"VATIOLENS_WEB_GRID_SOURCE", "a,b"}, {"VATIOLENS_WEB_GRID_MAX_AGE", "0s"}, {"VATIOLENS_WEB_PASSWORD_FILE", jwt}, {"VATIOLENS_WEB_DEADBAND_W", "NaN"}} {
		t.Run(x.k+x.v, func(t *testing.T) {
			t.Setenv(x.k, x.v)
			if _, e := LoadConfig(); e == nil {
				t.Fatal("invalid config accepted")
			}
		})
	}
	if e := os.Chmod(pw, 0644); e != nil {
		t.Fatal(e)
	}
	if _, e := LoadConfig(); e == nil {
		t.Fatal("world readable secret accepted")
	}
}
