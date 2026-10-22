// Команда synth генерирует синтетический набор данных в data/synthetic (формат CSV организаторов).
// Набор детерминирован; после правки генератора перегенерируйте и закоммитьте файлы — тест сверяет их.
//
//	go run ./cmd/synth                  # из services/go-api: пишет в ../../data/synthetic
//	go run ./cmd/synth -out /tmp/synth  # в другую папку
package main

import (
	"flag"
	"fmt"
	"log/slog"
	"os"

	"github.com/uselesska/alpha_q_colds/services/go-api/internal/synth"
)

func main() {
	out := flag.String("out", "../../data/synthetic", "куда писать CSV")
	flag.Parse()
	st, err := synth.Generate(*out)
	if err != nil {
		slog.Error("synth failed", "err", err)
		os.Exit(1)
	}
	fmt.Printf("%s: компаний %d (крупных %d), платежей %d, связей физлиц %d\n", *out, st.Companies, st.Large, st.Payments, st.Links)
}
