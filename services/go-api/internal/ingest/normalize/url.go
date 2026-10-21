package normalize

import (
	"errors"
	"net/url"
	"strings"
)

// trackingParams — метки рекламных и RSS-кампаний: одна статья с разными метками — один URL.
var trackingParams = map[string]bool{
	"yclid": true, "gclid": true, "fbclid": true, "_openstat": true, "from": true, "rss": true, "ref": true,
}

// CanonicalURL — абсолютная http(s)-ссылка без якоря, меток кампаний и порта по умолчанию,
// хост в нижнем регистре, параметры по алфавиту. Относительная ссылка разрешается от base.
func CanonicalURL(base *url.URL, raw string) (string, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return "", errors.New("empty url")
	}
	u, err := url.Parse(raw)
	if err != nil {
		return "", err
	}
	if !u.IsAbs() {
		if base == nil {
			return "", errors.New("relative url without base")
		}
		u = base.ResolveReference(u)
	}
	u.Scheme = strings.ToLower(u.Scheme)
	if (u.Scheme != "http" && u.Scheme != "https") || u.Hostname() == "" {
		return "", errors.New("not an http(s) url")
	}
	host := strings.ToLower(u.Hostname())
	if port := u.Port(); port != "" && !(u.Scheme == "http" && port == "80") && !(u.Scheme == "https" && port == "443") {
		host += ":" + port
	}
	u.Host, u.User, u.Fragment, u.RawFragment = host, nil, "", ""
	if u.Path == "" {
		u.Path = "/"
	}

	q := u.Query()
	for key := range q {
		if trackingParams[strings.ToLower(key)] || strings.HasPrefix(strings.ToLower(key), "utm_") {
			q.Del(key)
		}
	}
	u.RawQuery = q.Encode() // Encode сортирует параметры по ключу
	return u.String(), nil
}
