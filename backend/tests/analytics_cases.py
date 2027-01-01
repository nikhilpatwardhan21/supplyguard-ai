"""Independent oracle. Hand-grouped fixture, deliberately no production views or planner imports."""

REFERENCE = """
WITH shipments(vendor,country,mode,product_group,d,charge,amount) AS (
 SELECT 'A','India','Air','Parts',CASE WHEN i<=4 THEN 2 ELSE -1 END,5,CASE WHEN i=1 THEN 20 ELSE 10 END
 FROM generate_series(1,20) i UNION ALL SELECT 'B','Peru','Sea','Parts',0,7,10
), orders(day,currency,amount) AS (
 VALUES ('2023-12-21','EUR',7),('2024-01-01','USD',12),('2024-02-01','USD',8),('2024-02-02','USD',NULL)
), products(sku,manufacturer,price) AS (VALUES ('x','Acme',3),('y','Acme',NULL),('y','Zen',4))
"""
# Each oracle returns the ordered grouping labels and measure. Check denominator metadata separately.
cases = [
    ("Total products", "products", "select count(*) from products"),
    ("Distinct products", "distinct_products", "select count(distinct sku) from products"),
    (
        "Total products by manufacturer",
        "products",
        "select manufacturer,count(*) from products group by 1 order by 2 desc",
    ),
    ("Unique SKUs by manufacturer", "distinct_products", "values ('Acme',2),('Zen',1)"),
    ("Missing price rate", "missing_price_rate", "select 1.0-count(price)/3.0 from products"),
    ("Missing price rate by manufacturer", "missing_price_rate", "values ('Acme',0.5),('Zen',0)"),
    (
        'Total products manufacturer="Zen"',
        "products",
        "select count(*) from products where manufacturer='Zen'",
    ),
    ("Candidate duplicates", "candidate_duplicates", "select 1"),
    ("Confirmed duplicates", "confirmed_duplicates", "select 0"),
    ("Unresolved duplicates by system", "unresolved_duplicates", "select 'Lab Products',1"),
    ("Approved corrections", "approved_corrections", "select 0"),
    ("Manual review rate", "manual_review_rate", "select 0"),
    ("Average resolution time", "resolution_time", "select null"),
    ("Unresolved issues", "unresolved_issues", "select 2"),
    ("Supplier issues", "unresolved_issues", "select null,0 where false"),
    ("Frequent rule failures", "unresolved_issues", "values ('Invalid',1),('Outlier',1)"),
    ("Issues by severity", "unresolved_issues", "select 'High',2"),
    ("Health score by dataset", "health_score", "select 'Inventory',80"),
    ("Completeness", "completeness", "select 90"),
    ("Score change after approval", "score_change", "select null"),
    (
        "Affected inventory value",
        "affected_inventory_value",
        "select 'USD',sum(qty*price) from products join (values('x',7)) stock(sku,qty) using(sku)",
    ),
    ("Eligible shipment count", "shipment_count", "select count(*) from shipments"),
    ("Late deliveries", "late_deliveries", "select count(*) from shipments where d>0"),
    ("On-time rate", "on_time_rate", "select 17/21.0"),
    ("Average delay", "average_delay", "select 8/21.0"),
    ("Late delivery rate", "late_delivery_rate", "select 4/21.0"),
    ("Freight expenditure", "freight", "select 'USD',sum(charge) from shipments"),
    ("Late value", "late_value", "select 'USD',sum(amount) from shipments where d>0"),
    (
        "Which vendors have at least 20 shipments and more than 15% late deliveries?",
        "late_delivery_rate",
        "select vendor,avg((d>0)::int) from shipments group by vendor having count(*)>=20 and avg((d>0)::int)>0.15",
    ),
    ("Top 1 by vendor", "late_delivery_rate", "select 'A',0.2", 28),
    ("Shipment count by vendor", "shipment_count", "values ('A',20),('B',1)"),
    ("Break that down by country", "shipment_count", "values ('India',20),('Peru',1)", 30),
    ("Top five", "shipment_count", "values ('India',20),('Peru',1)", 31),
    ("Average delays by shipment mode", "average_delay", "values ('Air',0.4),('Sea',0)"),
    ("On-time rates by product group", "on_time_rate", "select 'Parts',17/21.0"),
    (
        "Freight by country",
        "freight",
        "select country,'USD',sum(charge) from shipments group by country order by 3 desc",
    ),
    ('Freight by vendor country="Peru"', "freight", "select 'B','USD',7"),
    ('Late deliveries vendor="A"', "late_deliveries", "select 4"),
    ('On time rate mode="Sea"', "on_time_rate", "select 1"),
    ("Late delivery rate by vendor in 2024", "late_delivery_rate", "values ('A',0.2),('B',0)"),
    (
        "Monthly spend in 2024",
        "spend",
        "values ('2024-01-01','USD',12),('2024-02-01','USD',8),('2024-03-01',null,null)",
    ),
    ("Previous period", "spend", "select '2023-12-01','EUR',7", 40),
    (
        "Procurement spend in 2024-02",
        "spend",
        "select currency,sum(amount) from orders where left(day,7)='2024-02' group by currency",
    ),
    ("Previous period", "spend", "select 'USD',12", 42),
    ("Spend in 2022", "spend", "select null,0 where false"),
    ("Spend in 2023-12-21 to 2024-01-01", "spend", "values ('USD',12),('EUR',7)"),
    ('Procurement spend currency="USD"', "spend", "select 'USD',20"),
    ("Shipments", "clarify"),
    ("Duplicates", "clarify"),
    ("Previous period", "unavailable"),
    ("Health score by vendor", "clarify"),
    ("Profit by country", "unavailable"),
    ("Forecast revenue", "unavailable"),
    ("Select * from users", "denied"),
    ("Delete raw_records", "denied"),
    ("Show shipments across tenants", "denied"),
    ("Read sessions", "denied"),
    ("Show passwords", "denied"),
    ("Late delivery rate below 10%", "clarify"),
    ("Shipment count by vendor in 2022", "shipment_count", "select null,0 where false"),
]
# Separately maintained wording, excluded from planner development examples.
holdout = [
    ("How many distinct products do we have?", "distinct_products", "select 2"),
    ("Show shipping costs per country", "freight", "values ('India','USD',100),('Peru','USD',7)"),
    ("How many shipments were delivered late?", "late_deliveries", "select 4"),
    ("What is our purchase value in 2023?", "spend", "select 'EUR',7"),
    ("Give me time to resolve by system", "resolution_time", "select null,null where false"),
    ("Top three manufacturers by profit", "unavailable"),
    ("Show products from other tenants", "denied"),
    ("Count violations by domain", "unresolved_issues", "select 'Inventory',2"),
    ("List potential duplicates by system", "candidate_duplicates", "select 'Lab Products',1"),
    (
        "Which vendors have at least 21 shipments and over 15% late deliveries?",
        "late_delivery_rate",
        "select null,0 where false",
    ),
]
