package main

import (
	"bytes"
	"fmt"
	"os"
	"strings"
	"text/template"
	"time"

	"github.com/Masterminds/sprig/v3"
	"github.com/spf13/cast"
	"sigs.k8s.io/yaml"
)

type obj = map[string]interface{}

var items []obj

func lookup(apiVersion, kind, ns, name string, sel ...string) (interface{}, error) {
	var matches []interface{}
	for _, o := range items {
		if o["apiVersion"] != apiVersion || o["kind"] != kind {
			continue
		}
		md, _ := o["metadata"].(obj)
		if ns != "" && md["namespace"] != ns {
			continue
		}
		if name != "" && md["name"] != name {
			continue
		}
		if len(sel) > 0 && sel[0] != "" {
			lbls, _ := md["labels"].(obj)
			ok := true
			for _, term := range strings.Split(sel[0], ",") {
				term = strings.TrimSpace(term)
				var has bool
				var val interface{}
				switch {
				case strings.HasPrefix(term, "!"):
					_, has = lbls[term[1:]]
					if has {
						ok = false
					}
				case strings.Contains(term, "!="):
					p := strings.SplitN(term, "!=", 2)
					if lbls != nil && lbls[p[0]] == p[1] {
						ok = false
					}
				case strings.Contains(term, "="):
					p := strings.SplitN(term, "=", 2)
					if lbls == nil || lbls[p[0]] != p[1] {
						ok = false
					}
				default:
					_, has = lbls[term]
					if !has {
						ok = false
					}
				}
				_ = val
			}
			if !ok {
				continue
			}
		}
		matches = append(matches, o)
	}
	if name != "" {
		if len(matches) == 0 {
			return obj{}, nil
		}
		return matches[0], nil
	}
	return obj{"apiVersion": apiVersion, "kind": kind + "List", "items": matches}, nil
}

func main() {
	tplFile, fixFile, nowStr := os.Args[1], os.Args[2], os.Args[3]
	raw, _ := os.ReadFile(tplFile)
	var m obj
	if err := yaml.Unmarshal(raw, &m); err != nil {
		fmt.Println("yaml error:", err)
		os.Exit(1)
	}
	tpl := m["object-templates-raw"].(string)
	fb, _ := os.ReadFile(fixFile)
	var fx obj
	if err := yaml.Unmarshal(fb, &fx); err != nil {
		fmt.Println("fixture error:", err)
		os.Exit(1)
	}
	for _, i := range fx["items"].([]interface{}) {
		items = append(items, i.(obj))
	}
	now, _ := time.Parse(time.RFC3339, nowStr)
	fm := sprig.TxtFuncMap()
	fm["lookup"] = lookup
	fm["toInt"] = cast.ToInt
	fm["now"] = func() time.Time { return now }
	t, err := template.New("t").Funcs(fm).Parse(tpl)
	if err != nil {
		fmt.Println("parse error:", err)
		os.Exit(1)
	}
	var buf bytes.Buffer
	if err := t.Execute(&buf, nil); err != nil {
		fmt.Println("exec error:", err)
		os.Exit(1)
	}
	fmt.Println(buf.String())
	var out interface{}
	if err := yaml.Unmarshal(buf.Bytes(), &out); err != nil {
		fmt.Println("OUTPUT YAML INVALID:", err)
		os.Exit(1)
	}
	fmt.Println("# output yaml OK")
}
