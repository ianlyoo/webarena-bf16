<?php
// Read only. Return matches for the task's literal value, never customer data.
declare(strict_types=1);
chdir('/var/www/magento2');
$c = (require 'app/etc/env.php')['db']['connection']['default'];
$db = new PDO('mysql:host='.$c['host'].';dbname='.$c['dbname'], $c['username'], $c['password']);
$db->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
$db->exec('START TRANSACTION READ ONLY');
$stmt=$db->prepare("SELECT parent_id AS order_id, entity_id AS address_id, address_type,
    BINARY company = ? AS company_matches, BINARY street = ? AS full_address_in_street,
    (TRIM(street)='456 Oak Avenue' AND city='New York' AND postcode='10001' AND region IN ('NY','New York')) AS address_matches
    FROM sales_order_address WHERE parent_id IN (2,299) ORDER BY entity_id");
$value='456 Oak Avenue, New York, NY, 10001';
$stmt->execute([$value,$value]);
$rows=[];
foreach($stmt->fetchAll(PDO::FETCH_ASSOC) as $r){
    $rows[]=['order_id'=>(int)$r['order_id'],'address_id'=>(int)$r['address_id'],'kind'=>$r['address_type'],
        'company_matches'=>(bool)$r['company_matches'],'full_address_in_street'=>(bool)$r['full_address_in_street'],'address_matches'=>(bool)$r['address_matches']];
}
$db->rollBack();
echo json_encode(['at'=>gmdate('c'),'rows'=>$rows],JSON_THROW_ON_ERROR),"\n";
