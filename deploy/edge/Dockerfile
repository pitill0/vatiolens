ARG GO_IMAGE=golang:1.27.4
FROM ${GO_IMAGE} AS build
WORKDIR /src
ENV GOMAXPROCS=2 GOTOOLCHAIN=local
COPY go.mod go.sum ./
RUN go mod download
COPY cmd/ cmd/
COPY internal/ internal/
RUN go test -p 2 -mod=readonly ./... && go vet -p 2 -mod=readonly ./...
RUN CGO_ENABLED=0 go build -mod=readonly -trimpath -ldflags='-s -w' -o /out/vatiolens-grid ./cmd/vatiolens-grid && \
    CGO_ENABLED=0 go build -mod=readonly -trimpath -ldflags='-s -w' -o /out/vatiolens-inverter ./cmd/vatiolens-inverter
FROM scratch AS grid
COPY --from=build /out/vatiolens-grid /usr/bin/vatiolens-grid
USER 65532:65532
ENTRYPOINT ["/usr/bin/vatiolens-grid"]
CMD ["run"]
FROM scratch AS inverter
COPY --from=build /out/vatiolens-inverter /usr/bin/vatiolens-inverter
USER 65532:65532
ENTRYPOINT ["/usr/bin/vatiolens-inverter"]
