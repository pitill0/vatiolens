package main

import (
	"context"
	"crypto/tls"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"
	"vatiolens/internal/webui"
)

func main() {
	c, e := webui.LoadConfig()
	if e != nil {
		log.Fatal(e)
	}
	handler, e := webui.New(c)
	if e != nil {
		log.Fatal(e)
	}
	srv := &http.Server{Addr: c.Listen, Handler: handler, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 40 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 16 << 10, TLSConfig: &tls.Config{MinVersion: tls.VersionTLS12}}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	done := make(chan struct{})
	go func() {
		defer close(done)
		<-ctx.Done()
		shutdown, cancel := context.WithTimeout(context.Background(), 20*time.Second)
		defer cancel()
		_ = srv.Shutdown(shutdown)
	}()
	log.Print("VatioLens Web starting (candidate presentation; read-only)")
	if c.TLSCert != "" {
		e = srv.ListenAndServeTLS(c.TLSCert, c.TLSKey)
	} else {
		e = srv.ListenAndServe()
	}
	if !errors.Is(e, http.ErrServerClosed) {
		log.Fatal("web listener failed")
	}
	<-done
}
