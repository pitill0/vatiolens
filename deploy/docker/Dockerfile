ARG GO_IMAGE=golang:1.27.4
FROM ${GO_IMAGE} AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY cmd/ cmd/
COPY internal/ internal/
RUN CGO_ENABLED=0 GOTOOLCHAIN=local go build -mod=readonly -trimpath -ldflags='-s -w' -o /out/vatiolens-grid ./cmd/vatiolens-grid
FROM scratch
COPY --from=build /out/vatiolens-grid /usr/bin/vatiolens-grid
USER 65532:65532
ENTRYPOINT ["/usr/bin/vatiolens-grid"]
CMD ["run", "-help"]
