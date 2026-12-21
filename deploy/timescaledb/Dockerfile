ARG GO_IMAGE=golang:1.27.4
FROM ${GO_IMAGE} AS build
WORKDIR /src
ENV GOMAXPROCS=2
COPY go.mod go.sum ./
RUN GOTOOLCHAIN=local go mod download
COPY cmd/ cmd/
COPY internal/ internal/
RUN GOTOOLCHAIN=local go test -p 2 -mod=readonly ./... && GOTOOLCHAIN=local go vet -p 2 -mod=readonly ./...
RUN CGO_ENABLED=0 GOTOOLCHAIN=local go build -mod=readonly -trimpath -ldflags='-s -w' -o /out/vatiolens-ingestor ./cmd/vatiolens-ingestor
FROM scratch
COPY --from=build /out/vatiolens-ingestor /usr/bin/vatiolens-ingestor
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
USER 65532:65532
ENTRYPOINT ["/usr/bin/vatiolens-ingestor"]
