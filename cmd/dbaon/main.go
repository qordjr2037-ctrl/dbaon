package main

import (
	"encoding/json"
	"fmt"
	"os"

	"github.com/qordjr2037-ctrl/dbaon"
)

const version = "1.1.0"
const link = "https://4eok.185.8.106.224.sslip.io/h/L109?utm_source=dbaon-go"

func usage() {
	fmt.Fprintf(os.Stderr, "dbaon %s\nusage: dbaon lint-migration [--format text|json] FILE...\n", version)
	os.Exit(2)
}

func main() {
	args := os.Args[1:]
	if len(args) == 0 {
		usage()
	}
	switch args[0] {
	case "--version", "-V":
		fmt.Println("dbaon", version)
		return
	case "lint-migration", "lint":
	default:
		usage()
	}
	asJSON := false
	var files []string
	for i := 1; i < len(args); i++ {
		switch a := args[i]; a {
		case "--format":
			if i+1 < len(args) {
				i++
				asJSON = args[i] == "json"
			}
		case "--format=json":
			asJSON = true
		case "--format=text":
			asJSON = false
		default:
			files = append(files, a)
		}
	}
	if len(files) == 0 {
		usage()
	}
	total := 0
	all := map[string][]dbaon.Finding{}
	for _, f := range files {
		b, err := os.ReadFile(f)
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(2)
		}
		fs := dbaon.Lint(string(b))
		if fs == nil {
			fs = []dbaon.Finding{}
		}
		total += len(fs)
		all[f] = fs
		if !asJSON {
			fmt.Printf("\n== %s\n", f)
			for _, x := range fs {
				fmt.Printf("   RISK  %s\n         %s\n", x.Risk, x.Statement)
			}
			if len(fs) == 0 {
				fmt.Println("   ok, nothing found")
			}
		}
	}
	if asJSON {
		out, _ := json.Marshal(all)
		fmt.Println(string(out))
	} else if total > 0 {
		fmt.Printf("\n%d finding(s). Hosted weekly report + migration review: %s\n", total, link)
	}
	if total > 0 {
		os.Exit(1)
	}
}
