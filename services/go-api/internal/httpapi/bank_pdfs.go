package httpapi

import (
	"encoding/json"
	"fmt"
	"mime"
	"net/http"
	"os"
	"path/filepath"
)

type BankPDFs struct {
	root  *os.Root
	files map[string]string
}

// OpenBankPDFs reads the case catalog as an allowlist for original PDFs.
func OpenBankPDFs(dir string) (*BankPDFs, error) {
	root, err := os.OpenRoot(dir)
	if err != nil {
		return nil, fmt.Errorf("open bank PDF directory: %w", err)
	}
	data, err := root.ReadFile("catalog.json")
	if err != nil {
		root.Close()
		return nil, fmt.Errorf("read bank PDF catalog: %w", err)
	}
	var catalog struct {
		Items []struct {
			ID   string `json:"id"`
			File string `json:"file"`
		} `json:"items"`
	}
	if err := json.Unmarshal(data, &catalog); err != nil {
		root.Close()
		return nil, fmt.Errorf("decode bank PDF catalog: %w", err)
	}
	files := make(map[string]string, len(catalog.Items))
	for _, document := range catalog.Items {
		if document.ID != "" && filepath.Base(document.File) == document.File && filepath.Ext(document.File) == ".pdf" {
			files[document.ID] = document.File
		}
	}
	return &BankPDFs{root: root, files: files}, nil
}

func (p *BankPDFs) Close() error {
	return p.root.Close()
}

func (p *BankPDFs) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	name, ok := p.files[r.PathValue("document_id")]
	if !ok {
		writeProblem(w, http.StatusNotFound, "bank_pdf_unavailable", "Оригинал PDF недоступен")
		return
	}
	file, err := p.root.Open(name)
	if err != nil {
		if os.IsNotExist(err) {
			writeProblem(w, http.StatusNotFound, "bank_pdf_unavailable", "Оригинал PDF недоступен")
		} else {
			internalError(w, r, err)
		}
		return
	}
	defer file.Close()
	stat, err := file.Stat()
	if err != nil {
		internalError(w, r, err)
		return
	}
	if !stat.Mode().IsRegular() {
		writeProblem(w, http.StatusNotFound, "bank_pdf_unavailable", "Оригинал PDF недоступен")
		return
	}
	w.Header().Set("Content-Type", "application/pdf")
	w.Header().Set("Content-Disposition", mime.FormatMediaType("inline", map[string]string{"filename": name}))
	w.Header().Set("X-Content-Type-Options", "nosniff")
	http.ServeContent(w, r, name, stat.ModTime(), file)
}
