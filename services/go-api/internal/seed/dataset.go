package seed

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
)

// Имена файлов кейса. Синтетика в data/synthetic лежит под теми же именами и в том же формате.
const (
	CompaniesFile = "df_Uid_data_hack.csv"
	LinksFile     = "df_Fid_Uid_link_hack.csv"
	PaymentsFile  = "df_Uid_payment_hack.csv"
)

var datasetFiles = []string{CompaniesFile, LinksFile, PaymentsFile}

// ErrNoData — ни в data/raw, ни в data/synthetic нет полного набора файлов.
var ErrNoData = errors.New("нет данных для загрузки")

// Dataset — набор из трёх CSV в одной папке.
type Dataset struct {
	Name string // raw | synthetic
	Dir  string
}

func (d Dataset) path(file string) string { return filepath.Join(d.Dir, file) }

// Find выбирает набор: want = raw | synthetic | auto. В режиме auto — data/raw, если там все три файла
// (данные организаторов лежат только локально), иначе data/synthetic, который есть в git.
func Find(dataDir, want string) (Dataset, error) {
	var names []string
	switch want {
	case "auto", "":
		names = []string{"raw", "synthetic"}
	case "raw", "synthetic":
		names = []string{want}
	default:
		return Dataset{}, fmt.Errorf("неизвестный набор %q: нужен raw, synthetic или auto", want)
	}
	for _, name := range names {
		ds := Dataset{Name: name, Dir: filepath.Join(dataDir, name)}
		if missing := ds.missing(); len(missing) == 0 {
			return ds, nil
		} else if want == name {
			return Dataset{}, fmt.Errorf("%w: в %s нет %v", ErrNoData, ds.Dir, missing)
		}
	}
	return Dataset{}, fmt.Errorf("%w: ни в %s, ни в %s нет полного набора %v", ErrNoData,
		filepath.Join(dataDir, "raw"), filepath.Join(dataDir, "synthetic"), datasetFiles)
}

func (d Dataset) missing() []string {
	var out []string
	for _, f := range datasetFiles {
		if st, err := os.Stat(d.path(f)); err != nil || st.IsDir() {
			out = append(out, f)
		}
	}
	return out
}

// checksums — sha256 каждого файла набора: по ним повторный запуск понимает, что грузить нечего.
func (d Dataset) checksums() (map[string]string, error) {
	out := make(map[string]string, len(datasetFiles))
	for _, name := range datasetFiles {
		f, err := os.Open(d.path(name))
		if err != nil {
			return nil, err
		}
		h := sha256.New()
		_, err = io.Copy(h, f)
		f.Close()
		if err != nil {
			return nil, fmt.Errorf("%s: %w", name, err)
		}
		out[name] = hex.EncodeToString(h.Sum(nil))
	}
	return out, nil
}
