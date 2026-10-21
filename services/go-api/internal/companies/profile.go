// Package companies описывает фактический контекст компании для API.
// AI-профиль чувствительности рассчитывается отдельно в py-ai.
package companies

import (
	"context"
	"errors"
	"time"
)

var ErrNotFound = errors.New("company profile not found")

type Store interface {
	Profile(ctx context.Context, companyID string) (Profile, error)
}

type Profile struct {
	CompanyID      string         `json:"company_id"`
	DataSource     string         `json:"data_source"`
	DataUpdatedAt  *time.Time     `json:"data_updated_at"`
	Industry       Industry       `json:"industry"`
	Scale          Scale          `json:"scale"`
	Location       Location       `json:"location"`
	BankProducts   BankProducts   `json:"bank_products"`
	ForeignTrade   ForeignTrade   `json:"foreign_trade"`
	Group          Group          `json:"group"`
	Counterparties Counterparties `json:"counterparties"`
	DataGaps       []string       `json:"data_gaps"`
}

type Industry struct {
	OKVEDCode *string `json:"okved_code"`
	OKVEDName *string `json:"okved_name"`
}

type Scale struct {
	// Денежные значения — десятичные строки, без потери точности numeric(20,2).
	AnnualRevenueRUB *string `json:"annual_revenue_rub"`
	EmployeesFNS     *string `json:"employees_fns"`
	EmployeesSPARK   *string `json:"employees_spark"`
}

type Location struct {
	City   *string `json:"city"`
	Region *string `json:"region"`
}

// nil — признак неизвестен; false — в данных явно указано отсутствие продукта.
type BankProducts struct {
	RKO        *bool `json:"rko"`
	Guarantees *bool `json:"guarantees"`
	Loans      *bool `json:"loans"`
	Leasing    *bool `json:"leasing"`
	Deposits   *bool `json:"deposits"`
	Payroll    *bool `json:"payroll"`
	Factoring  *bool `json:"factoring"`
}

type ForeignTrade struct {
	HasCustomsData *bool    `json:"has_customs_data"`
	Countries      []string `json:"countries"`
}

type Group struct {
	ID                  *string `json:"id"`
	KnownCompaniesCount *int64  `json:"known_companies_count"`
}

type Counterparties struct {
	Outgoing PaymentExposure `json:"outgoing"`
	Incoming PaymentExposure `json:"incoming"`
}

type PaymentExposure struct {
	CounterpartiesCount       int64              `json:"counterparties_count"`
	KnownIndustryCount        int64              `json:"known_industry_count"`
	TotalAmountRUB            string             `json:"total_amount_rub"`
	KnownIndustryPaymentShare *float64           `json:"known_industry_payment_share"`
	TopIndustries             []IndustryExposure `json:"top_industries"`
}

type IndustryExposure struct {
	OKVEDClass   string  `json:"okved_class"`
	AmountRUB    string  `json:"amount_rub"`
	PaymentShare float64 `json:"payment_share"`
}

// Complete отмечает отсутствующие ключевые данные; не подменяет пропуски догадками.
func (p *Profile) Complete() {
	p.DataGaps = []string{}
	missing := func(field string, absent bool) {
		if absent {
			p.DataGaps = append(p.DataGaps, field)
		}
	}
	missing("industry.okved_code", p.Industry.OKVEDCode == nil)
	missing("industry.okved_name", p.Industry.OKVEDName == nil)
	missing("scale.annual_revenue_rub", p.Scale.AnnualRevenueRUB == nil)
	missing("scale.employees", p.Scale.EmployeesFNS == nil && p.Scale.EmployeesSPARK == nil)
	missing("location.region", p.Location.Region == nil)
	for _, item := range []struct {
		field string
		value *bool
	}{
		{"rko", p.BankProducts.RKO}, {"guarantees", p.BankProducts.Guarantees},
		{"loans", p.BankProducts.Loans}, {"leasing", p.BankProducts.Leasing},
		{"deposits", p.BankProducts.Deposits}, {"payroll", p.BankProducts.Payroll}, {"factoring", p.BankProducts.Factoring},
	} {
		missing("bank_products."+item.field, item.value == nil)
	}
	missing("foreign_trade.has_customs_data", p.ForeignTrade.HasCustomsData == nil)
	missing("foreign_trade.countries", p.ForeignTrade.HasCustomsData != nil && *p.ForeignTrade.HasCustomsData && len(p.ForeignTrade.Countries) == 0)
	missing("counterparties.outgoing.industries", p.Counterparties.Outgoing.KnownIndustryCount < p.Counterparties.Outgoing.CounterpartiesCount)
	missing("counterparties.incoming.industries", p.Counterparties.Incoming.KnownIndustryCount < p.Counterparties.Incoming.CounterpartiesCount)
}
